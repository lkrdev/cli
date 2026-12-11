import json
import os
import sqlite3
import sys
import types
import urllib.parse
from datetime import UTC, datetime, timedelta
from typing import Literal, Self, Union, cast

import requests
import typer
from looker_sdk.error import SDKError
from looker_sdk.rtl import serialize
from looker_sdk.rtl.api_settings import ApiSettings, PApiSettings, SettingsConfig
from looker_sdk.rtl.auth_session import AuthSession, CryptoHash, OAuthSession
from looker_sdk.rtl.auth_token import AccessToken, AuthToken
from looker_sdk.rtl.requests_transport import RequestsTransport
from looker_sdk.rtl.transport import (
    LOOKER_API_ID,
    HttpMethod,
    PTransportSettings,
    Response,
    Transport,
    TransportOptions,
)
from pydantic import BaseModel, Field, computed_field

from lkr.classes import LkrCtxObj, LookerApiKey
from lkr.constants import LOOKER_API_VERSION, OAUTH_CLIENT_ID, OAUTH_REDIRECT_URI
from lkr.custom_types import NewTokenCallback
from lkr.extended_sdk_methods import ExtendedLooker40SDK as Looker40SDK
from lkr.logger import logger
from lkr.utils import deep_get as get

__all__ = [
    "ApiKeyAuthSession",
    "DbOAuthSession",
    "get_auth",
    "init_api_key_sdk",
    "init_sdk",
    "is_auth_expired",
    "normalize_base_url",
]


def normalize_base_url(base_url: str) -> tuple[str, str]:
    cleaned = (base_url or "").strip()
    if not cleaned.startswith("http"):
        cleaned = f"https://{cleaned}"
    parsed = urllib.parse.urlparse(cleaned)
    origin = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, "", "", "", ""))
    clean_netloc = (
        parsed.netloc.split(":")[0]
        .removesuffix(".cloud.looker.com")
        .removesuffix(".looker.com")
    )
    return origin, clean_netloc



def is_auth_expired(e: Exception) -> bool:
    from lkr.exceptions import InvalidRefreshTokenError

    return isinstance(e, InvalidRefreshTokenError) or (
        "invalid_grant" in str(e) or "token expired" in str(e)
    )


ACCESS_TOKEN_LAG = timedelta(seconds=15)


def get_auth(
    ctx: Union["typer.Context", LkrCtxObj],
) -> Union["SqlLiteAuth", "ApiKeyAuth"]:
    if isinstance(ctx, LkrCtxObj):
        lkr_ctx = ctx
    else:
        raw_ctx = get(ctx, ["obj", "ctx_lkr"])
        if not isinstance(raw_ctx, LkrCtxObj):
            logger.error("No Looker context found")
            raise typer.Exit(1)
        lkr_ctx = raw_ctx
    if lkr_ctx.use_sdk == "api_key" and lkr_ctx.api_key:
        if (sql_auth := SqlLiteAuth(lkr_ctx))._get_access_token_auth():
            return sql_auth
        logger.debug("Using API key authentication")
        return ApiKeyAuth(lkr_ctx.api_key, use_production=lkr_ctx.use_production)
    return SqlLiteAuth(lkr_ctx)


class ApiKeyApiSettings(ApiSettings):
    def __init__(self, api_key: LookerApiKey) -> None:
        self.api_key = api_key
        super().__init__()
        self.agent_tag = "lkr-cli-api-key"

    def read_config(self) -> SettingsConfig:
        return SettingsConfig(
            base_url=self.api_key.base_url,
            client_id=self.api_key.client_id,
            client_secret=self.api_key.client_secret,
            verify_ssl=str(self.api_key.verify_ssl).lower(),
        )


class OAuthApiSettings(ApiSettings):
    def __init__(
        self,
        base_url: str,
        port: int = 8000,
        redirect_uri: str | None = None,
    ) -> None:
        self.base_url = base_url
        self.port = port
        self.redirect_uri = (
            redirect_uri or os.getenv("LKR_OAUTH_REDIRECT_URI") or OAUTH_REDIRECT_URI
        )
        super().__init__()
        self.agent_tag = "lkr-cli-oauth"

    def read_config(self) -> SettingsConfig:
        return SettingsConfig(
            base_url=self.base_url,
            looker_url=self.base_url,
            client_id=OAUTH_CLIENT_ID,
            client_secret="",  # PKCE doesn't need client secret
            redirect_uri=self.redirect_uri,
        )


class ApiKeyAuthSession(AuthSession):
    def __init__(
        self,
        settings: PApiSettings,
        transport: Transport,
        deserialize: serialize.TDeserialize,
        api_version: str,
        *,
        use_production: bool,
    ) -> None:
        super().__init__(settings, transport, deserialize, api_version)
        self.use_production = use_production

    def _login(
        self, transport_options: TransportOptions | None = None
    ) -> None:
        super()._login(transport_options or {})
        if not self.use_production:
            self._switch_to_dev_mode()

    def _switch_to_dev_mode(self) -> Response:
        logger.debug("Switching to dev mode")
        config = self.settings.read_config()
        if "base_url" in config:
            url = f"{config['base_url']}/api/{LOOKER_API_VERSION}/session"
            return self.transport.request(
                method=HttpMethod.PATCH,
                path=url,
                body=json.dumps({"workspace_id": "dev"}).encode("utf-8"),
                transport_options={
                    "headers": {
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {self.token.access_token}",
                    }
                },
            )
        else:
            raise ValueError("Base URL not found in settings")


class DbOAuthSession(OAuthSession):
    def __init__(
        self,
        *,
        settings: PApiSettings,
        transport: Transport,
        deserialize: serialize.TDeserialize,
        serialize: serialize.TSerialize,
        crypto: CryptoHash,
        version: str,
        use_production: bool,
        new_token_callback: NewTokenCallback,
    ) -> None:
        super().__init__(
            settings=settings,
            transport=transport,
            deserialize=deserialize,
            serialize=serialize,
            crypto=crypto,
            version=version,
        )
        self.new_token_callback = new_token_callback
        self.use_production = use_production

    def _login(
        self, transport_options: TransportOptions | None = None
    ) -> None:
        if not self.token.refresh_token:
            raise SDKError("Access token has expired, run lkr auth add-access-token")
        prev_refresh_token = self.token.refresh_token
        super()._login(transport_options or {})
        self.token.refresh_token = self.token.refresh_token or prev_refresh_token
        if not self.use_production:
            self._switch_to_dev_mode()

        self.new_token_callback(self.token)

    def redeem_auth_code(
        self,
        auth_code: str,
        code_verifier: str | None = None,
        transport_options: TransportOptions | None = None,
    ) -> None:
        super().redeem_auth_code(auth_code, code_verifier, transport_options)
        if not self.use_production:
            try:
                self._switch_to_dev_mode()
            except Exception as e:  # noqa: BLE001
                logger.error(f"Failed to switch to development mode: {e}")
                raise typer.Exit(1)
        self.new_token_callback(self.token)

    def _switch_to_workspace(
        self, workspace_id: Literal["dev", "production"]
    ) -> Response:
        logger.debug(f"Switching to {workspace_id} mode")
        config = self.settings.read_config()
        if "base_url" in config:
            url = f"{config['base_url']}/api/{LOOKER_API_VERSION}/session"
            return self.transport.request(
                method=HttpMethod.PATCH,
                path=url,
                body=json.dumps({"workspace_id": workspace_id}).encode("utf-8"),
                transport_options={
                    "headers": {
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {self.token.access_token}",
                    }
                },
            )
        else:
            raise ValueError("Base URL not found in settings")

    def _switch_to_dev_mode(self) -> Response:
        return self._switch_to_workspace("dev")


def get_auth_session(
    base_url: str,
    new_token_callback: NewTokenCallback,
    *,
    use_production: bool,
    access_token: AccessToken | None = None,
    port: int = 8000,
    redirect_uri: str | None = None,
) -> DbOAuthSession:
    settings = OAuthApiSettings(base_url, port=port, redirect_uri=redirect_uri)
    transport = MonkeyPatchTransport.configure(settings)
    auth = DbOAuthSession(
        settings=settings,
        transport=transport,
        deserialize=cast(serialize.TDeserialize, serialize.deserialize40),
        serialize=cast(serialize.TSerialize, serialize.serialize40),
        crypto=CryptoHash(),
        version=LOOKER_API_VERSION,
        new_token_callback=new_token_callback,
        use_production=use_production,
    )
    if access_token:
        auth.token.set_token(access_token)
    return auth


def init_api_key_sdk(api_key: LookerApiKey, use_production: bool) -> Looker40SDK:
    from looker_sdk.rtl import serialize

    settings = ApiKeyApiSettings(api_key)
    settings.is_configured()
    transport = RequestsTransport.configure(settings)
    return Looker40SDK(
        auth=ApiKeyAuthSession(
            settings,
            transport,
            cast(serialize.TDeserialize, serialize.deserialize40),
            LOOKER_API_VERSION,
            use_production=use_production,
        ),
        deserialize=serialize.deserialize40,  # type: ignore
        serialize=serialize.serialize40,  # type: ignore
        transport=transport,
        api_version=LOOKER_API_VERSION,
    )


# monkey patch to remove the LOOKER_API_ID header when exchanging the code for a token
def monkey_patch_prepare_request(session: requests.Session) -> None:
    original_prepare_request = session.prepare_request

    def prepare_request(
        self: requests.Session,
        request: requests.Request,
        *args: object,
        **kwargs: object,
    ) -> requests.PreparedRequest:
        x = original_prepare_request(request, *args, **kwargs)
        if (
            x.headers.get(LOOKER_API_ID)
            and x.path_url.endswith("/api/token")
            and request.method == "POST"
        ):
            x.headers.pop(LOOKER_API_ID)
        return x

    session.prepare_request = types.MethodType(prepare_request, session)  # type: ignore


class MonkeyPatchTransport(RequestsTransport):
    def __init__(
        self, settings: PTransportSettings, session: requests.Session
    ) -> None:
        super().__init__(settings, session)
        monkey_patch_prepare_request(self.session)


def init_oauth_sdk(
    base_url: str,
    new_token_callback: NewTokenCallback,
    *,
    access_token: AccessToken | None = None,
    use_production: bool = False,
    port: int = 8000,
    redirect_uri: str | None = None,
) -> Looker40SDK:
    """Default dependency configuration"""
    settings = OAuthApiSettings(base_url, port=port, redirect_uri=redirect_uri)
    settings.is_configured()
    transport = MonkeyPatchTransport.configure(settings)

    auth = get_auth_session(
        base_url,
        new_token_callback,
        access_token=access_token,
        use_production=use_production,
        port=port,
        redirect_uri=redirect_uri,
    )
    return Looker40SDK(
        auth=auth,
        deserialize=serialize.deserialize40,  # type: ignore
        serialize=serialize.serialize40,  # type: ignore
        transport=transport,
        api_version=LOOKER_API_VERSION,
    )


class CurrentAuth(BaseModel):
    instance_name: str
    access_token: str
    refresh_token: str
    refresh_expires_at: str = Field(
        default_factory=lambda: (
            datetime.now(UTC) + timedelta(days=30)
        ).isoformat()
    )
    token_type: str
    expires_in: int
    base_url: str
    from_db: bool = False
    use_production: bool = False

    @property
    def valid_refresh_token(self) -> bool:
        if not self.refresh_expires_at:
            return False
        cutoff = datetime.now(UTC) + (
            timedelta(0) if self.refresh_token else ACCESS_TOKEN_LAG
        )
        dt = datetime.fromisoformat(self.refresh_expires_at)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt > cutoff

    @computed_field
    @property
    def expires_at(self) -> str:
        return (
            datetime.now(UTC) + timedelta(seconds=self.expires_in)
        ).isoformat()

    @classmethod
    def from_access_token(
        cls,
        *,
        access_token: AccessToken | AuthToken,
        instance_name: str,
        base_url: str,
        use_production: bool,
    ) -> "CurrentAuth":
        return cls(
            instance_name=instance_name,
            access_token=access_token.access_token or "",
            refresh_token=access_token.refresh_token or "",
            token_type=access_token.token_type or "",
            expires_in=access_token.expires_in or 0,
            base_url=base_url,
            from_db=False,
            use_production=use_production,
        )

    @classmethod
    def from_db_row(cls, row: sqlite3.Row) -> "CurrentAuth":
        expires_at_dt = datetime.fromisoformat(row["expires_at"])
        if expires_at_dt.tzinfo is None:
            expires_at_dt = expires_at_dt.replace(tzinfo=UTC)
        now_utc = datetime.now(UTC)
        expires_in = int((expires_at_dt - now_utc).total_seconds())
        return cls(
            instance_name=row["instance_name"],
            access_token=row["access_token"],
            refresh_token=row["refresh_token"],
            token_type=row["token_type"],
            expires_in=max(1, expires_in),
            refresh_expires_at=row["refresh_expires_at"],
            base_url=row["base_url"],
            from_db=True,
            use_production=row["use_production"],
        )

    def to_access_token(self) -> AccessToken:
        return AccessToken(
            access_token=self.access_token,
            refresh_token=self.refresh_token,
            token_type=self.token_type,
            expires_in=self.expires_in,
        )

    def set_token(
        self,
        connection: sqlite3.Connection,
        *,
        new_token: AccessToken | AuthToken | None = None,
        commit: bool = True,
        keep_current: bool = False,
    ) -> None:
        expires_at = (
            datetime.now(UTC)
            + timedelta(seconds=(new_token.expires_in or 0) if new_token else 0)
        ).isoformat()
        has_refresh = (
            new_token.refresh_token if new_token else None
        ) or self.refresh_token
        refresh_expires_at = (
            (datetime.fromisoformat(expires_at) + timedelta(days=30)).isoformat()
            if has_refresh
            else expires_at
        )
        if self.from_db and new_token:
            if (
                new_token.refresh_token
                and new_token.refresh_token != self.refresh_token
            ):
                self.refresh_token = new_token.refresh_token
                self.refresh_expires_at = refresh_expires_at
            self.access_token = new_token.access_token or self.access_token
            self.token_type = new_token.token_type or self.token_type
            connection.execute(
                "UPDATE auth SET access_token = ?, refresh_token = ?, refresh_expires_at = ?, token_type = ?, expires_at = ? WHERE instance_name = ?",
                (
                    self.access_token,
                    self.refresh_token,
                    self.refresh_expires_at,
                    self.token_type,
                    expires_at,
                    self.instance_name,
                ),
            )
        else:
            connection.execute(
                "INSERT OR REPLACE INTO auth (instance_name, access_token, refresh_token, refresh_expires_at, token_type, expires_at, current_instance, base_url, use_production) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    self.instance_name,
                    self.access_token,
                    self.refresh_token,
                    refresh_expires_at,
                    self.token_type,
                    expires_at,
                    0 if keep_current else 1,
                    self.base_url,
                    self.use_production,
                ),
            )
        if commit:
            connection.commit()


class SqlLiteAuth:
    def __init__(self, ctx: LkrCtxObj, db_path: str = "~/.lkr/auth.db") -> None:
        self.ctx = ctx
        self.db_path = os.path.expanduser(db_path)
        # Ensure the directory exists
        db_dir = os.path.dirname(self.db_path)
        os.makedirs(db_dir, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS auth (
                id INTEGER PRIMARY KEY AUTOINCREMENT, 
                instance_name TEXT, 
                access_token TEXT, 
                refresh_token TEXT, 
                refresh_expires_at TEXT, 
                token_type TEXT, 
                expires_at TEXT, 
                current_instance BOOLEAN, 
                base_url TEXT, 
                use_production BOOLEAN
            )
            """
        )
        self.conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_auth_instance_name ON auth(instance_name)"
        )
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(auth)").fetchall()}
        if "session_dev" not in cols:
            self.conn.execute(
                "ALTER TABLE auth ADD COLUMN session_dev BOOLEAN DEFAULT 0"
            )
        self.conn.commit()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: types.TracebackType | None,
    ) -> None:
        pass

    def add_auth(
        self,
        instance_name: str,
        base_url: str,
        access_token: AuthToken | AccessToken,
        use_production: bool,
    ) -> None:
        self.conn.execute("UPDATE auth SET current_instance = 0")
        CurrentAuth.from_access_token(
            access_token=access_token,
            instance_name=instance_name,
            base_url=base_url,
            use_production=use_production,
        ).set_token(self.conn, commit=False, new_token=access_token)
        self.conn.commit()

    def add_access_token(
        self,
        base_url: str,
        access_token: AuthToken | AccessToken,
        use_production: bool,
    ) -> str:
        origin, clean_netloc = normalize_base_url(base_url)
        instance_name = f"token-{'prod' if use_production else 'dev'}-{clean_netloc}"
        CurrentAuth.from_access_token(
            access_token=access_token,
            instance_name=instance_name,
            base_url=origin,
            use_production=use_production,
        ).set_token(self.conn, commit=True, new_token=access_token, keep_current=True)
        return instance_name

    def _get_access_token_auth(self) -> CurrentAuth | None:
        if not self.ctx.base_url:
            return None
        origin, _ = normalize_base_url(self.ctx.base_url)
        row = self.conn.execute(
            "SELECT instance_name, access_token, refresh_token, refresh_expires_at, token_type, expires_at, base_url, use_production FROM auth WHERE base_url = ? AND use_production = ? AND (refresh_token IS NULL OR refresh_token = '')",
            (origin, self.ctx.use_production),
        ).fetchone()
        if row:
            curr = CurrentAuth.from_db_row(row)
            if curr.valid_refresh_token:
                return curr
            self.delete_auth(curr.instance_name)
        return None

    def set_current_instance(self, instance_name: str) -> None:
        self.conn.execute(
            "UPDATE auth SET current_instance = CASE WHEN instance_name = ? THEN 1 ELSE 0 END",
            (instance_name,),
        )
        self.conn.commit()

    def _get_current_auth(self) -> CurrentAuth | None:
        if self.ctx.oauth_account:
            cursor = self.conn.execute(
                "SELECT instance_name, access_token, refresh_token, refresh_expires_at, token_type, expires_at, base_url, use_production FROM auth WHERE instance_name = ?",
                (self.ctx.oauth_account,),
            )
            row = cursor.fetchone()
            if row:
                return CurrentAuth.from_db_row(row)
            logger.error("couldnt find oauth account in db, run lkr auth login")
            raise typer.Exit(1)
        if self.ctx.base_url and not self.ctx.force_oauth:
            if curr := self._get_access_token_auth():
                return curr
            logger.error(
                "No valid access token found for base URL, run lkr auth add-access-token"
            )
            raise typer.Exit(1)
        cursor = self.conn.execute(
            "SELECT instance_name, access_token, refresh_token, refresh_expires_at, token_type, expires_at, base_url, use_production FROM auth WHERE current_instance = 1"
        )
        row = cursor.fetchone()
        if row:
            return CurrentAuth.from_db_row(row)
        return None

    def get_current_instance(self) -> str | None:
        current_auth = self._get_current_auth()
        if current_auth:
            return current_auth.instance_name
        return None

    def get_current_sdk(self, prompt_refresh_invalid_token: bool = True) -> Looker40SDK:
        current_auth = self._get_current_auth()
        if current_auth:
            if not current_auth.valid_refresh_token:
                if not current_auth.refresh_token:
                    self.delete_auth(current_auth.instance_name)
                    logger.error(
                        f"Access token for {current_auth.instance_name} has expired, run lkr auth add-access-token"
                    )
                    raise typer.Exit(1)
                from lkr.exceptions import InvalidRefreshTokenError

                if prompt_refresh_invalid_token:
                    self._cli_confirm_refresh_token(current_auth, quiet=True)
                else:
                    raise InvalidRefreshTokenError(current_auth.instance_name)

            def refresh_current_token(token: AccessToken | AuthToken) -> None:
                current_auth.set_token(self.conn, new_token=token, commit=True)

            target_use_production = (
                False if not self.ctx.use_production else current_auth.use_production
            )
            sdk = init_oauth_sdk(
                current_auth.base_url,
                new_token_callback=refresh_current_token,
                access_token=current_auth.to_access_token(),
                use_production=target_use_production,
            )
            if prompt_refresh_invalid_token:
                import sys

                try:
                    was_authenticated = sdk.auth.is_authenticated
                    sdk.auth.authenticate({})
                    if current_auth.use_production and isinstance(
                        sdk.auth, DbOAuthSession
                    ):
                        if not target_use_production:
                            if was_authenticated:
                                sdk.auth._switch_to_dev_mode()
                            self.conn.execute(
                                "UPDATE auth SET session_dev = 1 WHERE instance_name = ?",
                                (current_auth.instance_name,),
                            )
                            self.conn.commit()
                        else:
                            row = self.conn.execute(
                                "SELECT session_dev FROM auth WHERE instance_name = ?",
                                (current_auth.instance_name,),
                            ).fetchone()
                            if row and row["session_dev"]:
                                if was_authenticated:
                                    sdk.auth._switch_to_workspace("production")
                                self.conn.execute(
                                    "UPDATE auth SET session_dev = 0 WHERE instance_name = ?",
                                    (current_auth.instance_name,),
                                )
                                self.conn.commit()
                except Exception as e:
                    if (
                        current_auth.refresh_token
                        and is_auth_expired(e)
                        and sys.stdin.isatty()
                    ):
                        self._cli_confirm_refresh_token(current_auth, quiet=False)
                        return self.get_current_sdk(
                            prompt_refresh_invalid_token=False
                        )
                    raise

            return sdk

        else:
            logger.error("No current instance found, please login")
            raise typer.Exit(1)

    def delete_auth(self, instance_name: str) -> None:
        self.conn.execute("DELETE FROM auth WHERE instance_name = ?", (instance_name,))
        self.conn.commit()

    def list_auth(self) -> list[tuple[str, str, bool, bool]]:
        cutoff_iso = (datetime.now(UTC) + ACCESS_TOKEN_LAG).isoformat()
        cursor = self.conn.execute(
            "SELECT instance_name, base_url, current_instance, use_production FROM auth WHERE (refresh_token IS NOT NULL AND refresh_token != '') OR expires_at > ? ORDER BY instance_name ASC",
            (cutoff_iso,),
        )
        rows = cursor.fetchall()
        return [
            (
                row["instance_name"],
                row["base_url"],
                row["current_instance"],
                row["use_production"],
            )
            for row in rows
        ]

    def _cli_confirm_refresh_token(
        self, current_auth: CurrentAuth, quiet: bool = True
    ) -> Looker40SDK | None:
        from typer import confirm

        from lkr.auth.oauth import OAuth2PKCE
        from lkr.exceptions import InvalidRefreshTokenError

        confirmed = (
            True
            if quiet
            else confirm(
                f"Press enter to refresh the token for {current_auth.instance_name}",
                default=True,
            )
        )
        if confirmed:

            def add_auth(token: AccessToken | AuthToken) -> None:
                current_auth.set_token(self.conn, commit=True, new_token=token)

            # Initialize OAuth2 PKCE flow
            is_headless = not os.environ.get("DISPLAY") and (
                "SSH_CLIENT" in os.environ
                or "SSH_TTY" in os.environ
                or sys.stdin is None
                or not sys.stdin.isatty()
            )
            oauth = OAuth2PKCE(
                new_token_callback=add_auth,
                use_production=current_auth.use_production,
                no_browser=is_headless,
            )
            login_response = oauth.initiate_login(current_auth.base_url)
            oauth.auth_code = login_response["auth_code"]
            token = oauth.exchange_code_for_token()
            if not token:
                raise InvalidRefreshTokenError(current_auth.instance_name)
            else:
                from lkr.logger import logger

                logger.info(
                    f"Successfully refreshed token for {current_auth.instance_name}"
                )
                return self.get_current_sdk(prompt_refresh_invalid_token=False)
        return None


class ApiKeyAuth:
    def __init__(self, api_key: LookerApiKey, use_production: bool) -> None:
        self.api_key = api_key
        self.use_production = use_production

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: types.TracebackType | None,
    ) -> None:
        pass

    def add_auth(
        self,
        instance_name: str,
        base_url: str,
        access_token: AuthToken | AccessToken,
        use_production: bool,
    ) -> None:
        raise NotImplementedError("ApiKeyAuth does not support adding auth")

    def delete_auth(self, instance_name: str) -> None:
        raise NotImplementedError("ApiKeyAuth does not support deleting auth")

    def list_auth(self) -> list[tuple[str, str, bool, bool]]:
        raise NotImplementedError("ApiKeyAuth does not support listing auth")

    def set_current_instance(self, instance_name: str) -> None:
        raise NotImplementedError(
            "ApiKeyAuth does not support setting current instance"
        )

    def _get_current_auth(self) -> CurrentAuth | None:
        raise NotImplementedError("ApiKeyAuth does not support getting current auth")

    def _cli_confirm_refresh_token(
        self, current_auth: CurrentAuth, quiet: bool = True
    ) -> Looker40SDK | None:
        raise NotImplementedError(
            "ApiKeyAuth does not support confirming refresh token"
        )

    def get_current_sdk(self, **kwargs: object) -> Looker40SDK:
        return init_api_key_sdk(self.api_key, self.use_production)

    def get_current_instance(self) -> str | None:
        raise NotImplementedError(
            "ApiKeyAuth does not support getting current instance"
        )


def init_sdk(
    base_url: str | None = None,
    client_id: str | None = None,
    client_secret: str | None = None,
    verify_ssl: bool | None = None,
    use_production: bool = True,
    instance_name: str | None = None,
) -> Looker40SDK:
    resolved_base_url = base_url or os.environ.get("LOOKERSDK_BASE_URL")
    resolved_client_id = client_id or os.environ.get("LOOKERSDK_CLIENT_ID")
    resolved_client_secret = (
        client_secret or os.environ.get("LOOKERSDK_CLIENT_SECRET")
    )

    resolved_verify_ssl: bool
    if verify_ssl is not None:
        resolved_verify_ssl = verify_ssl
    else:
        if "LOOKERSDK_VERIFY_SSL" in os.environ:
            verify_ssl_str = os.environ.get("LOOKERSDK_VERIFY_SSL", "true").lower()
            resolved_verify_ssl = verify_ssl_str not in ("false", "0", "f")
        else:
            resolved_verify_ssl = True

    if resolved_base_url or resolved_client_id or resolved_client_secret:
        if resolved_base_url and not instance_name:
            sql_auth = SqlLiteAuth(
                LkrCtxObj(base_url=resolved_base_url, use_production=use_production)
            )
            if sql_auth._get_access_token_auth():
                return sql_auth.get_current_sdk(prompt_refresh_invalid_token=False)
        if not (
            resolved_base_url and resolved_client_id and resolved_client_secret
        ):
            missing = []
            if not resolved_base_url:
                missing.append("base_url")
            if not resolved_client_id:
                missing.append("client_id")
            if not resolved_client_secret:
                missing.append("client_secret")
            raise ValueError(
                f"Incomplete API key configuration. Missing: {', '.join(missing)}"
            )
        api_key = LookerApiKey(
            client_id=resolved_client_id,
            client_secret=resolved_client_secret,
            base_url=resolved_base_url,
            verify_ssl=resolved_verify_ssl,
        )
        return init_api_key_sdk(api_key, use_production=use_production)

    ctx = LkrCtxObj(
        force_oauth=True, oauth_account=instance_name, use_production=use_production
    )
    sql_auth = SqlLiteAuth(ctx)
    return sql_auth.get_current_sdk()


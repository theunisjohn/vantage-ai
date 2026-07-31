import uuid

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    REFRESH_TOKEN_EXPIRE_DAYS,
    get_current_user,
    require_minimum_role,
)
from ....core.database import get_app_db
from ....orm.pydantic.auth import (
    AcceptInviteRequest,
    ApiKeyResponse,
    CreateGroupRequest,
    ForgotPasswordRequest,
    GroupListResponse,
    GroupResponse,
    HasRootResponse,
    InviteInfoResponse,
    InviteResponse,
    InviteTokenResponse,
    InviteUserRequest,
    LoginRequest,
    MeResponse,
    MessageResponse,
    RefreshResponse,
    ReinviteRequest,
    ResetInfoResponse,
    ResetPasswordRequest,
    RoleResponse,
    SetupRootUserRequest,
    TokenResponse,
    UiPrefs,
    UpdateGroupRequest,
    UpdateProfileRequest,
    UpdateUserRequest,
    UserListResponse,
    UserResponse,
)
from ....orm.repository.database import root_user_exists
from .service import (
    accept_invite,
    clear_api_key,
    create_new_group,
    delete_security_group,
    get_invite_info,
    get_reset_info,
    get_security_group,
    get_security_user,
    get_ui_prefs,
    get_ui_role_for_clearance,
    invite_new_user,
    list_all_roles,
    list_security_groups,
    list_security_users,
    login_user,
    logout_all_sessions,
    logout_user,
    refresh_tokens,
    regenerate_invite,
    request_password_reset,
    reset_password,
    rotate_api_key,
    send_invite_email,
    send_reset_email,
    setup_root_user,
    update_own_profile,
    update_security_group,
    update_security_user,
    update_ui_prefs,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_REFRESH_COOKIE = "refresh_token"
_ACCESS_COOKIE = "access_token"


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    response.set_cookie(
        key=_ACCESS_COOKIE,
        value=access_token,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        key=_REFRESH_COOKIE,
        value=refresh_token,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(_ACCESS_COOKIE, path="/")
    response.delete_cookie(_REFRESH_COOKIE, path="/auth")


@router.post("/setup", response_model=UserResponse, status_code=201)
async def setup(
    body: SetupRootUserRequest,
    db: AsyncSession = Depends(get_app_db),
):
    user = await setup_root_user(
        db, email=body.email, full_name=body.full_name, password=body.password,
    )
    return user


@router.get("/hasroot", response_model=HasRootResponse)
async def hasroot(db: AsyncSession = Depends(get_app_db)):
    """System setup probe: true once a root user has been created.

    Unauthenticated by design — the bootstrap UI calls this on a blank
    install before any login exists, to decide whether to render the
    setup wizard or the login form.
    """
    return HasRootResponse(has_root=await root_user_exists(db))


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_app_db),
):
    access_token, raw_refresh = await login_user(db, email=body.email, password=body.password)
    _set_auth_cookies(response, access_token, raw_refresh)
    return TokenResponse(access_token=access_token)


@router.post("/refresh", response_model=RefreshResponse)
async def refresh(
    response: Response,
    refresh_token: str | None = Cookie(None),
    db: AsyncSession = Depends(get_app_db),
):
    if not refresh_token:
        raise HTTPException(status_code=401, detail="Missing refresh token")

    new_access, new_raw_refresh = await refresh_tokens(db, raw_refresh_token=refresh_token)
    _set_auth_cookies(response, new_access, new_raw_refresh)
    return RefreshResponse(access_token=new_access)


@router.post("/logout", response_model=MessageResponse)
async def logout(
    response: Response,
    refresh_token: str | None = Cookie(None),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_app_db),
):
    await logout_user(db, raw_refresh_token=refresh_token)
    _clear_auth_cookies(response)
    return MessageResponse(message="Logged out")


@router.post("/logout-all", response_model=MessageResponse)
async def logout_all(
    response: Response,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_app_db),
):
    count = await logout_all_sessions(db, user_id=current_user["sub"])
    _clear_auth_cookies(response)
    return MessageResponse(message=f"Revoked {count} session(s)")


@router.get("/me", response_model=MeResponse)
async def me(current_user: dict = Depends(get_current_user)):
    return MeResponse(
        sub=current_user["sub"],
        email=current_user["email"],
        full_name=current_user.get("full_name"),
        groups=current_user.get("groups", []),
        roles=current_user.get("roles", []),
        clearance_level=current_user.get("clearance_level"),
        is_root=current_user.get("is_root", False),
    )


@router.patch("/me/profile", response_model=MessageResponse)
async def update_my_profile(
    body: UpdateProfileRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_app_db),
):
    """Self-service: change your own full name and/or password. A new
    password requires the current one. Name changes show up everywhere
    once the JWT is reissued (next refresh/sign-in)."""
    await update_own_profile(
        db,
        current_user["sub"],
        full_name=body.full_name,
        current_password=body.current_password,
        new_password=body.new_password,
    )
    return MessageResponse(message="Profile updated")


@router.get("/me/prefs", response_model=UiPrefs)
async def get_my_prefs(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_app_db),
):
    """The caller's stored UI preferences (theme/mode/consumer style)."""
    return UiPrefs(**await get_ui_prefs(db, current_user["sub"]))


@router.patch("/me/prefs", response_model=UiPrefs)
async def update_my_prefs(
    body: UiPrefs,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_app_db),
):
    """Merge the provided keys into the caller's stored UI preferences, so
    the last chosen look follows the user across browsers and devices."""
    merged = await update_ui_prefs(
        db, current_user["sub"], body.model_dump(exclude_none=True),
    )
    return UiPrefs(**merged)


@router.get("/uiroles")
async def uiroles(current_user: dict = Depends(get_current_user)):
    """UI role definition matching the user's clearance level.

    Filters `backend/config/ui_roles.json` by the JWT's clearance level
    and returns the matching role entry (dashboard route, navitems,
    api_permissions) for the frontend to render.
    """
    return get_ui_role_for_clearance(current_user.get("clearance_level"))


@router.get("/groups", response_model=list[GroupListResponse])
async def list_groups(
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_security_groups(db)


@router.post("/groups", response_model=GroupResponse, status_code=201)
async def create_group(
    body: CreateGroupRequest,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    group = await create_new_group(
        db,
        name=body.name,
        description=body.description,
        classification_level=body.classification_level,
        parent_group_id=body.parent_group_id,
        is_fixed=body.is_fixed,
        workspaces=body.workspaces,
        roles=body.roles,
        document_collections=body.document_collections,
    )
    return group


@router.get("/roles", response_model=list[RoleResponse])
async def list_roles(
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_all_roles(db)


@router.get("/groups/{group_id}", response_model=GroupResponse)
async def get_group(
    group_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_security_group(db, group_id)


@router.patch("/groups/{group_id}", response_model=GroupResponse)
async def update_group(
    group_id: uuid.UUID,
    body: UpdateGroupRequest,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_security_group(
        db,
        group_id,
        name=body.name,
        description=body.description,
        classification_level=body.classification_level,
        parent_group_id=body.parent_group_id,
        is_fixed=body.is_fixed,
        workspaces=body.workspaces,
        roles=body.roles,
        document_collections=body.document_collections,
    )


@router.delete("/groups/{group_id}", status_code=204)
async def delete_group(
    group_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    """Delete a group and its role/workspace/collection links. Fixed groups
    (e.g. Administrators) answer 409."""
    await delete_security_group(db, group_id)


@router.post("/users/invite", response_model=InviteResponse, status_code=201)
async def invite_user(
    body: InviteUserRequest,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    """Create an 'invited' account and email its one-time invite link via
    the configured SMTP settings.

    The raw token appears in this response only. When the mail can't be
    sent (SMTP unconfigured/unreachable), ``email_sent`` is false and the
    admin shares the /invite/<token> link manually."""
    user, raw_token, expires_at = await invite_new_user(
        db,
        email=body.email,
        full_name=body.full_name,
        group_ids=body.groups,
        allow_api=body.allow_api,
    )
    email_sent, email_error = False, None
    if body.invite_base_url:
        email_sent, email_error = await send_invite_email(
            to=user.email,
            full_name=body.full_name,
            base_url=body.invite_base_url,
            raw_token=raw_token,
            expires_at=expires_at,
        )
    return InviteResponse(
        **user.model_dump(),
        invite_token=raw_token,
        invite_expires_at=expires_at,
        email_sent=email_sent,
        email_error=email_error,
    )


@router.post("/users/{user_id}/invite", response_model=InviteTokenResponse)
async def reinvite_user(
    user_id: uuid.UUID,
    body: ReinviteRequest | None = None,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    """Mint a fresh invite link for an account still in 'invited' status and
    email it via the configured SMTP settings."""
    user, raw_token, expires_at = await regenerate_invite(db, user_id)
    email_sent, email_error = False, None
    base_url = body.invite_base_url if body else None
    if base_url:
        email_sent, email_error = await send_invite_email(
            to=user.email,
            full_name=user.full_name,
            base_url=base_url,
            raw_token=raw_token,
            expires_at=expires_at,
        )
    return InviteTokenResponse(
        invite_token=raw_token,
        invite_expires_at=expires_at,
        email_sent=email_sent,
        email_error=email_error,
    )


@router.get("/invite/{token}", response_model=InviteInfoResponse)
async def invite_info(
    token: str,
    db: AsyncSession = Depends(get_app_db),
):
    """Public: validate an invite link for the accept page."""
    user = await get_invite_info(db, token)
    return InviteInfoResponse(email=user.email, full_name=user.full_name)


@router.post("/invite/{token}/accept", response_model=MessageResponse)
async def accept_invite_endpoint(
    token: str,
    body: AcceptInviteRequest,
    db: AsyncSession = Depends(get_app_db),
):
    """Public: the invitee sets their password. The account moves to
    'accepted' and waits for an administrator to activate it."""
    await accept_invite(db, token, password=body.password, full_name=body.full_name)
    return MessageResponse(
        message="Invite accepted. An administrator will activate your account."
    )


@router.post("/password/forgot", response_model=MessageResponse)
async def forgot_password(
    body: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_app_db),
):
    """Public: request a password-reset link by email.

    Always answers with the same message — whether the address is known,
    unknown, or not resettable — so the endpoint can't be used to probe
    which emails have accounts. The mail send is best-effort for the same
    reason: an SMTP failure must not change the response."""
    minted = await request_password_reset(db, email=body.email)
    if minted is not None and body.reset_base_url:
        user, raw_token, expires_at = minted
        await send_reset_email(
            to=user.email,
            full_name=user.full_name,
            base_url=body.reset_base_url,
            raw_token=raw_token,
            expires_at=expires_at,
        )
    return MessageResponse(
        message="If that email has an account, a reset link is on its way."
    )


@router.get("/password/reset/{token}", response_model=ResetInfoResponse)
async def reset_info(
    token: str,
    db: AsyncSession = Depends(get_app_db),
):
    """Public: validate a reset link for the reset page."""
    user = await get_reset_info(db, token)
    return ResetInfoResponse(email=user.email)


@router.post("/password/reset/{token}", response_model=MessageResponse)
async def reset_password_endpoint(
    token: str,
    body: ResetPasswordRequest,
    db: AsyncSession = Depends(get_app_db),
):
    """Public: consume the reset link and set the new password. All existing
    sessions are revoked."""
    await reset_password(db, token, password=body.password)
    return MessageResponse(message="Password updated. You can sign in now.")


@router.get("/users", response_model=list[UserListResponse])
async def list_users(
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_security_users(db)


@router.get("/users/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_security_user(db, user_id)


@router.patch("/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: uuid.UUID,
    body: UpdateUserRequest,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_security_user(
        db,
        user_id,
        email=body.email,
        full_name=body.full_name,
        password=body.password,
        status=body.status,
        groups=body.groups,
        allow_api=body.allow_api,
    )


@router.post("/users/{user_id}/api-key", response_model=ApiKeyResponse, status_code=201)
async def generate_user_api_key(
    user_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    """Generate or regenerate the user's API key. The raw key is returned ONCE."""
    return await rotate_api_key(db, user_id)


@router.delete("/users/{user_id}/api-key", status_code=204)
async def revoke_user_api_key(
    user_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    await clear_api_key(db, user_id)

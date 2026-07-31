import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field

# Mirrors app.orm.models.auth.USER_STATUSES.
UserStatus = Literal["invited", "accepted", "active", "blocked"]

PASSWORD_RULE = (
    "Password must be at least 8 characters and include an uppercase letter and a number."
)


def _check_password_strength(value: str) -> str:
    if len(value) < 8 or not re.search(r"[A-Z]", value) or not re.search(r"[0-9]", value):
        raise ValueError(PASSWORD_RULE)
    return value


# Account-password policy shared by every schema that sets a password:
# root setup, invite acceptance, password reset, profile edit, user update.
NewPassword = Annotated[str, AfterValidator(_check_password_strength)]


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class CreateGroupRequest(BaseModel):
    name: str
    description: str
    classification_level: str = "UNCLASSIFIED"
    parent_group_id: uuid.UUID | None = None
    is_fixed: bool = False
    workspaces: list[uuid.UUID] = []
    roles: list[uuid.UUID] = []
    document_collections: list[uuid.UUID] = []


class UpdateGroupRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    classification_level: str | None = None
    parent_group_id: uuid.UUID | None = None
    is_fixed: bool | None = None
    workspaces: list[uuid.UUID] | None = None
    roles: list[uuid.UUID] | None = None
    document_collections: list[uuid.UUID] | None = None


class GroupResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    classification_level: str
    parent_group_id: uuid.UUID | None
    is_fixed: bool
    workspaces: list[uuid.UUID] = []
    roles: list[uuid.UUID] = []
    document_collections: list[uuid.UUID] = []

    model_config = {"from_attributes": True}


class GroupWorkspaceResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str


class GroupRoleResponse(BaseModel):
    id: uuid.UUID
    name: str
    clearance_level: int


class GroupDocumentCollectionResponse(BaseModel):
    id: uuid.UUID
    name: str


class RoleResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    clearance_level: int


class GroupListResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    classification_level: str
    parent_group_id: uuid.UUID | None
    parent_group_name: str | None
    is_fixed: bool
    user_count: int
    workspaces: list[GroupWorkspaceResponse]
    roles: list[GroupRoleResponse]
    document_collections: list[GroupDocumentCollectionResponse]


class InviteUserRequest(BaseModel):
    """Users are created by invitation — no password here; the invitee sets
    their own via the one-time invite link."""
    email: EmailStr
    full_name: str | None = None
    groups: list[uuid.UUID] = []
    allow_api: bool = False
    # Frontend origin used to compose the emailed invite link
    # (``<base>/invite/<token>``). When omitted no email is attempted and
    # the caller falls back to sharing the returned token manually.
    invite_base_url: str | None = Field(default=None, max_length=200)


class ReinviteRequest(BaseModel):
    invite_base_url: str | None = Field(default=None, max_length=200)


class UpdateUserRequest(BaseModel):
    email: EmailStr | None = None
    full_name: str | None = None
    password: NewPassword | None = None
    status: UserStatus | None = None
    groups: list[uuid.UUID] | None = None
    allow_api: bool | None = None


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    status: str
    groups: list[uuid.UUID] = []
    allow_api: bool = False
    api_key_prefix: str | None = None

    model_config = {"from_attributes": True}


class InviteResponse(UserResponse):
    """Returned once at invite time — the raw token is never shown again.
    ``email_sent`` reports the SMTP attempt; on failure ``email_error``
    explains it and the token doubles as a manual-share fallback."""
    invite_token: str
    invite_expires_at: datetime
    email_sent: bool = False
    email_error: str | None = None


class InviteTokenResponse(BaseModel):
    invite_token: str
    invite_expires_at: datetime
    email_sent: bool = False
    email_error: str | None = None


class InviteInfoResponse(BaseModel):
    """What the public accept page may see about a pending invite."""
    email: str
    full_name: str | None


class AcceptInviteRequest(BaseModel):
    password: NewPassword
    full_name: str | None = None


class ForgotPasswordRequest(BaseModel):
    """Public self-service reset request. ``reset_base_url`` is injected by
    the SvelteKit server action (its own origin), never by the browser, and
    composes the emailed link (``<base>/reset/<token>``)."""
    email: EmailStr
    reset_base_url: str | None = Field(default=None, max_length=200)


class ResetInfoResponse(BaseModel):
    """What the public reset page may see about a live reset token."""
    email: str


class ResetPasswordRequest(BaseModel):
    password: NewPassword


class UpdateProfileRequest(BaseModel):
    """Self-service profile edit. Setting a new password requires the
    current one; ``full_name`` alone needs no password."""
    full_name: str | None = Field(default=None, max_length=255)
    current_password: str | None = None
    new_password: NewPassword | None = None


class UiPrefs(BaseModel):
    """Per-user UI preferences; all optional so PATCH merges what's sent."""
    theme: str | None = Field(default=None, max_length=32)
    mode: str | None = Field(default=None, max_length=32)
    consumer_style: str | None = Field(default=None, max_length=32)


class UserGroupResponse(BaseModel):
    id: uuid.UUID
    name: str
    classification_level: str


class UserListResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    status: str
    groups: list[UserGroupResponse]
    allow_api: bool = False
    api_key_prefix: str | None = None


class ApiKeyResponse(BaseModel):
    """Returned exactly once when an API key is generated/regenerated. The raw
    key is never persisted nor returned again."""
    api_key: str
    api_key_prefix: str


class SetupRootUserRequest(BaseModel):
    email: EmailStr
    full_name: str | None = None
    password: NewPassword


class HasRootResponse(BaseModel):
    has_root: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class RefreshResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class MeResponse(BaseModel):
    sub: str
    email: str
    full_name: str | None
    groups: list[str]
    roles: list[str]
    clearance_level: int | None
    is_root: bool


class MessageResponse(BaseModel):
    message: str

"""Sign-up, sign-in and the signed-in user's own account."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Response

from app import schemas as s
from app.deps import AdminCaller, AdminDb, CallerDep, DesktopCaller, UserDb

router = APIRouter(tags=["accounts"])


def _todo():
    raise HTTPException(501, "Not built yet")


@router.get("/privacy")
def privacy_policy() -> s.PrivacyPolicy:
    _todo()


@router.post("/auth/signup", status_code=202)
def sign_up(body: s.SignUp) -> s.Message:
    _todo()


@router.post("/auth/resend-code", status_code=202)
def resend_code(body: s.EmailOnly) -> s.Message:
    _todo()


@router.post("/auth/verify-email")
def verify_email(body: s.VerifyEmail) -> s.Message:
    _todo()


@router.post("/auth/signin")
def sign_in(body: s.SignIn) -> s.SignedIn:
    _todo()


@router.post("/auth/signout", status_code=204)
def sign_out(caller: CallerDep) -> None:
    _todo()


@router.post("/auth/forgot-password", status_code=202)
def forgot_password(body: s.EmailOnly) -> s.Message:
    _todo()


@router.post("/auth/reset-password")
def reset_password(body: s.ResetPassword) -> s.Message:
    _todo()


@router.get("/me")
def get_me(caller: CallerDep, db: UserDb) -> s.Me:
    _todo()


@router.patch("/me")
def update_me(body: s.UpdateMe, caller: DesktopCaller, db: UserDb) -> s.Me:
    _todo()


@router.post("/me/password", status_code=204)
def change_password(body: s.ChangePassword, caller: DesktopCaller, db: UserDb) -> None:
    _todo()


@router.post("/me/personal-email", status_code=202)
def add_personal_email(body: s.EmailOnly, caller: DesktopCaller, db: UserDb) -> s.Message:
    _todo()


@router.post("/me/personal-email/verify")
def verify_personal_email(body: s.CodeOnly, caller: DesktopCaller, db: UserDb) -> s.Me:
    _todo()


@router.delete("/me/personal-email")
def remove_personal_email(caller: DesktopCaller, db: UserDb) -> s.Me:
    _todo()


@router.get("/me/sessions")
def list_sessions(caller: DesktopCaller, db: UserDb) -> list[s.SessionOut]:
    _todo()


@router.delete("/me/sessions/{session_id}", status_code=204)
def end_session(session_id: UUID, caller: DesktopCaller, db: UserDb) -> None:
    _todo()


@router.get("/me/export", response_class=Response)
def export_my_data(caller: DesktopCaller, db: UserDb):
    """A zip with a JSON file of every row the user owns, plus their resumes."""
    _todo()


@router.post("/me/delete", status_code=204)
def delete_me(body: s.DeleteMe, caller: DesktopCaller, db: UserDb) -> None:
    _todo()


@router.get("/admin/users")
def list_users(admin: AdminCaller, db: AdminDb) -> list[s.AdminUser]:
    _todo()


@router.patch("/admin/users/{user_id}")
def update_role(user_id: UUID, body: s.UpdateRole, admin: AdminCaller, db: AdminDb) -> s.AdminUser:
    _todo()

"""Sign-up, sign-in and the signed-in user's own account."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Request, Response
from fastapi.responses import StreamingResponse

from app import schemas as s
from app.accounts import account, export, limits, privacy, signing
from app.accounts.profile import refuse_null_characters
from app.deps import AdminCaller, AdminDb, CallerDep, DesktopCaller, UserDb

router = APIRouter(
    tags=["accounts"],
    route_class=limits.body_limit(lambda: 64 * 1024, "This is too large to send"),
)


@router.get("/privacy")
def privacy_policy() -> s.PrivacyPolicy:
    return s.PrivacyPolicy(version=privacy.VERSION, text=privacy.text())


@router.post("/auth/signup", status_code=202)
def sign_up(body: s.SignUp, request: Request) -> s.Message:
    email = signing.clean(body.email)
    limits.sending_code(request, email)
    signing.sign_up(email, body.password, body.consent, body.consent_version)
    return s.Message(message="We sent you an email. Enter the code in it to confirm your address.")


@router.post("/auth/resend-code", status_code=202)
def resend_code(body: s.EmailOnly, request: Request, background: BackgroundTasks) -> s.Message:
    email = signing.clean(body.email)
    limits.sending_code(request, email)
    signing.resend_code(email, background)
    return s.Message(
        message="If this address is waiting to be confirmed, a new code is on its way."
    )


@router.post("/auth/verify-email")
def verify_email(body: s.VerifyEmail, request: Request) -> s.Message:
    email = signing.clean(body.email)
    limits.trying_code(request, email)
    return s.Message(message=signing.verify_email(email, body.code))


@router.post("/auth/signin")
def sign_in(body: s.SignIn, request: Request) -> s.SignedIn:
    email = signing.clean(body.email)
    limits.signing_in(request, email)
    refuse_null_characters(body.label)
    token, expires_at, user = signing.sign_in(email, body.password, body.client, body.label)
    return s.SignedIn(token=token, expires_at=expires_at, user=s.Me.model_validate(user))


@router.post("/auth/signout", status_code=204)
def sign_out(caller: CallerDep) -> None:
    signing.sign_out(caller.user_id, caller.session_id)


@router.post("/auth/forgot-password", status_code=202)
def forgot_password(body: s.EmailOnly, request: Request, background: BackgroundTasks) -> s.Message:
    email = signing.clean(body.email)
    limits.sending_code(request, email)
    signing.forgot_password(email, background)
    return s.Message(
        message="If this address has an account, a code to reset the password is on its way."
    )


@router.post("/auth/reset-password")
def reset_password(body: s.ResetPassword, request: Request) -> s.Message:
    email = signing.clean(body.email)
    limits.trying_code(request, email)
    signing.reset_password(email, body.code, body.new_password)
    return s.Message(message="Your password is changed. Sign in with the new one.")


@router.get("/me")
def get_me(caller: CallerDep, db: UserDb) -> s.Me:
    return account.own_user(db, caller)


@router.patch("/me")
def update_me(body: s.UpdateMe, caller: DesktopCaller, db: UserDb) -> s.Me:
    user = account.own_user(db, caller)
    if body.digest_enabled is not None:
        user.digest_enabled = body.digest_enabled
        db.commit()
    return user


@router.post("/me/password", status_code=204)
def change_password(body: s.ChangePassword, caller: DesktopCaller, db: UserDb) -> None:
    limits.own_account("password", caller.user_id)
    account.change_password(db, caller, body.current_password, body.new_password)


@router.post("/me/personal-email", status_code=202)
def add_personal_email(body: s.EmailOnly, caller: DesktopCaller, db: UserDb) -> s.Message:
    limits.own_account("personal", caller.user_id, 6)
    account.add_personal_email(db, caller, body.email)
    return s.Message(message="We sent an email to this address. Enter the code in it to add it.")


@router.post("/me/personal-email/verify")
def verify_personal_email(
    body: s.CodeOnly, caller: DesktopCaller, db: UserDb, background: BackgroundTasks
) -> s.Me:
    limits.own_account("personal-code", caller.user_id, 20)
    return account.verify_personal_email(db, caller, body.code, background)


@router.delete("/me/personal-email")
def remove_personal_email(caller: DesktopCaller, db: UserDb) -> s.Me:
    return account.remove_personal_email(db, caller)


@router.get("/me/sessions")
def list_sessions(caller: DesktopCaller, db: UserDb) -> list[s.SessionOut]:
    return account.list_sessions(db, caller)


@router.delete("/me/sessions/{session_id}", status_code=204)
def end_session(session_id: UUID, caller: DesktopCaller, db: UserDb) -> None:
    account.end_session(db, session_id)


@router.get("/me/export", response_class=Response)
def export_my_data(caller: DesktopCaller, db: UserDb):
    """A zip with a JSON file of every row the user owns, plus their resumes."""
    limits.own_account("export", caller.user_id)
    return StreamingResponse(
        export.stream(db, caller.user_id),
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="my-data.zip"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/me/delete", status_code=204)
def delete_me(body: s.DeleteMe, caller: DesktopCaller, db: UserDb) -> None:
    limits.own_account("password", caller.user_id)
    account.delete_account(db, caller, body.password)


@router.get("/admin/users")
def list_users(admin: AdminCaller, db: AdminDb) -> list[s.AdminUser]:
    return account.list_users(db)


@router.patch("/admin/users/{user_id}")
def update_role(user_id: UUID, body: s.UpdateRole, admin: AdminCaller, db: AdminDb) -> s.AdminUser:
    return account.update_role(db, user_id, body.role)

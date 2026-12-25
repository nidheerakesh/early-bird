"""Two made-up people with resumes, for tests/stack. Runs inside the API's container."""

import hashlib
import os
from pathlib import Path

from app import clock, security
from app.db import system_session, user_session
from app.models import Application, Profile, Resume, StatusEvent, User
from cryptography.fernet import Fernet

for name in ("asha", "bilal"):
    with system_session() as session:
        user = User(
            email=f"{name}@college.example",
            email_verified_at=clock.now(),
            password_hash=security.hash_password("only for this test"),
            role="student",
            consent_version="1",
            consent_at=clock.now(),
        )
        session.add(user)
        session.commit()
    content = f"%PDF made-up resume of {name}".encode() * 50_000
    stored = Path(os.environ["RESUME_DIR"], f"{name}-resume")
    stored.write_bytes(Fernet(os.environ["RESUME_KEY"]).encrypt(content))
    with user_session(user.id) as session:
        resume = Resume(
            user_id=user.id,
            label="Main",
            filename="resume.pdf",
            content_type="application/pdf",
            size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            storage_name=stored.name,
        )
        session.add_all([Profile(user_id=user.id), resume])
        session.flush()
        application = Application(
            user_id=user.id, organisation="Example", role="Intern – naïve ✓", resume_id=resume.id
        )
        session.add(application)
        session.flush()
        session.add(
            StatusEvent(
                user_id=user.id, application_id=application.id, new_status="saved", origin="manual"
            )
        )
        session.commit()

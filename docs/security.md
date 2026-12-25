# Security

## Report a problem

If you find a way to see someone else's data, get in without an account, or anything like it, please report it privately. On GitHub, open the repository's [Security tab](https://github.com/nidheerakesh/early-bird/security) and choose **Report a vulnerability**. Only the maintainer can read it. Do not open an issue, because everyone can read those.

Say what you did, what happened, and which version you used. Try it only on your own account or [your own test server](../README.md#run-it-for-development). Please do not look at other people's data, slow the server down, or publish the problem before it is fixed. This is a student project, so expect an answer in about a week. There is no reward.

## What whoever runs the server can see

Admins cannot see anyone's profile, resumes or applications in the app, and the database refuses to show them to the admin screens.

The person who runs the server is different. They can read its database and files directly, and they hold the key that resumes are encrypted with. So they could read every profile, application, note and resume if they chose to. They cannot see passwords, because only a scrambled form is stored. Join only a server run by someone you trust.

## What the project protects against

| Threat | What is done about it |
| --- | --- |
| One user reading another's data | The database itself checks who is asking for every private row. The app's database login cannot turn that off, and a test tries to on every change. |
| Someone listening on the network | HTTPS only, with certificates that renew themselves. The app refuses anything else, and port 443 is the only one open to everyone. |
| Guessing passwords or codes | Limited tries for each address, slow password hashing, and codes that expire. A caller cannot fake their address to get more tries. |
| A stolen copy of the database or a backup | Passwords and sign-in tokens are stored only as hashes. Resumes are encrypted. Backups are encrypted with a key that is not on the server. |
| Harmful uploads | Resumes are checked by type and size, stored under made-up names and never opened on the server. |
| Tricks in web pages and emails the server reads | They are treated as plain text, never as instructions or web code. |
| A break-in through one part of the server | Each part runs in its own container, without administrator rights, on a read-only file system. The database cannot be reached from the internet, or reach it. |
| Harmful changes to the code | Outside contributions are checked without any secrets. Tools used in the checks are pinned to exact versions. |
| A fake app update | Signed releases. The app installs only what the owner's key has signed. |
| Leaked logs | Resumes, answers, emails, addresses, tokens and links with parameters are kept out of them. |

It does not protect against someone who controls your computer, or the person who runs the server.

## Settings the repository's owner should turn on

In the repository's **Settings**, under **Advanced Security**:

- **Private vulnerability reporting.** Without it, the button above is missing. [GitHub's guide](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository)
- **Secret scanning** and **Push protection**, which stop many keys before they are published
- **Dependabot alerts** and **Dependabot security updates**

Under **Rules**, protect `main`: changes only through pull requests, with the checks passing.

## If a secret gets out

Anything pushed to a public repository must be treated as read by strangers, even if it was there for a minute. Deleting it is not enough. Replace it first, then clean up.

| What leaked | What to do |
| --- | --- |
| Email, alert mailbox or search key | Make a new one at the provider, delete the old one, put the new one in `.env`, run `sudo docker compose up -d` |
| A database password | The database cannot be reached from outside, so there is time. Set a new one with `ALTER ROLE ... PASSWORD` in the database and the same in `.env`, then run `sudo docker compose up -d` |
| `RESUME_KEY` | It is only useful with the resume files. If those may be out too, treat it as a leak of the resumes, and tell the people affected. |
| The private backup key | Make a new pair and change `BACKUP_PUBLIC_KEY`. Delete all old copies after a new one is stored. |
| The release signing key | See [releases.md](releases.md#if-the-signing-key-leaks) |
| The whole `.env` | All of the above |

If people's personal data may have been seen by someone else, tell them quickly and plainly. India's data protection law also has rules about reporting this, so look up what applies.

# Backups

Every night at about 2:30 in India, the server copies the database and all resumes to storage outside Azure. If the server breaks or the credit runs out, you can rebuild everything somewhere else from a copy.

Copies are encrypted with [age](https://github.com/FiloSottile/age), which uses a pair of keys. The **public** key locks a copy and lives on the server. The **private** key opens it and stays with you. Someone who gets into the server or the storage cannot open old copies.

## What you must keep, away from the server

| What | Why | Where |
| --- | --- | --- |
| The private backup key | No copy can be opened without it | Password manager, and a copy on a USB stick or on paper |
| `RESUME_KEY`, from `.env` | Resumes are encrypted a second time with it. The backup does not hold it, so without it restored resumes cannot be opened. | The same places |
| The other values in `.env`, except the database passwords | Saves you from collecting the email and search keys again | Password manager |

If you lose one of the first two, no one can recover the data for you. Check today that both are there.

## Set it up

### 1. Make the key pair, on your own computer

```sh
sudo apt install age
age-keygen -o openings-backup-key.txt
```

It prints the public key, which starts with `age1`. The file holds the private key. Save the whole file in your password manager and make the second copy. The file itself must never be on the server, except for the few minutes of a restore.

### 2. Get storage outside Azure

Any place [rclone](https://rclone.org/#providers) knows will do. Two that cost nothing at this size:

- **Backblaze B2** is the simpler one for a server. The [first 10 GB are free](https://www.backblaze.com/cloud-storage/pricing). Create a private bucket, then under **Application Keys** make a key that can reach only that bucket.
- **Google Drive** gives 15 GB, but needs more setup. rclone's built-in access to it is being retired in 2026, so [make your own client ID](https://rclone.org/drive/#making-your-own-client-id) and publish it. If you leave it in "Testing", the sign-in ends after a week and backups stop.

### 3. Connect the server to it

On the server:

```sh
sudo apt install age rclone
sudo rclone config
```

Choose `n` for a new remote, name it `elsewhere`, and pick your storage from the list. For B2, enter the **keyID** as the account and the **applicationKey** as the key, and accept the rest. For Google Drive, answer **no** when it asks to open a browser, and follow what it says about running a command on your own computer. For its scope, pick `drive.file`, so the server can see only the files it made.

Test it. This should show nothing, and no error. Use your bucket's name, or any folder name on Google Drive:

```sh
sudo rclone mkdir elsewhere:my-bucket/openings
sudo rclone lsf elsewhere:my-bucket/openings
```

### 4. Turn it on

In `/opt/early-bird/deploy`, open `.env` with `sudo nano .env` and fill in:

```
BACKUP_PUBLIC_KEY=age1...
BACKUP_REMOTE=elsewhere:my-bucket/openings
BACKUP_KEEP_DAYS=30
```

Then set the timer and make the first copy right away:

```sh
sudo ./install-timers
sudo systemctl start openings-backup
journalctl -u openings-backup -n 20
```

The last line should say `Stored backup-` with the date.

### 5. Prove that it can be restored

A backup nobody has tried is only a hope. Do the check below now, and again every few months.

## Check a copy without changing anything

Bring the private key over for a moment. `/dev/shm` is memory, so the key is not written to the server's disk. From your own computer, with your server's name and the key you sign in with:

```sh
scp -i ~/.ssh/openings.pem openings-backup-key.txt azureuser@tracker.example.org:/dev/shm/key.txt
```

On the server:

```sh
cd /opt/early-bird/deploy
sudo backup/restore --check latest /dev/shm/key.txt
rm /dev/shm/key.txt
```

It unpacks the newest copy next to the live data, counts what is in it, tries `RESUME_KEY` on a resume, and removes it again. The app keeps running. The last line should say `The backup can be restored`.

## Restore

**On the same server,** bring the private key over as above, then:

```sh
sudo rclone lsf elsewhere:my-bucket/openings       # the copies there are
sudo backup/restore latest /dev/shm/key.txt        # or a name from that list
rm /dev/shm/key.txt
```

It asks you to type `restore`. Everything is unpacked and checked before the live data is touched, so a damaged copy or the wrong key changes nothing. The app is away for a few seconds at the end. The data it replaced is kept until you run `sudo backup/restore --forget-old`. Do that once you are sure, because it holds personal data too.

**On a new server,** at Azure or any other host:

1. Follow [server-on-azure.md](server-on-azure.md) up to and including `./setup`. Do not start the server yet.
2. In the new `.env`, replace `RESUME_KEY` with the old one from your password manager. Keep the new database passwords. Fill in the rest.
3. Connect rclone as in step 3 above.
4. Run `sudo docker compose build`, then restore as above.
5. Run `sudo ./install-timers`.

If the server's name changed, everyone enters the new address in the app and signs in again.

A restore also brings back what was deleted after the copy was made. If someone deleted their account in that time, delete it again. To find them, compare with the emails you got, or ask.

## When something goes wrong

If a backup fails, `ADMIN_ALERT_EMAIL` gets an email with the reason. A second check each morning at about 9:00 emails you if no copy was stored for two days, the daily scan did not run, a part of the server is down, or the disk is nearly full. To look yourself:

```sh
systemctl list-timers 'openings-*'
journalctl -u openings-backup -n 50
sudo ./watch
```

If the email itself cannot be sent, `systemctl --failed` still shows what failed. Look there once a month.

## Good to know

- A copy is three files in a folder such as `backup-20270115T210312Z`. The time is in UTC.
- Copies older than `BACKUP_KEEP_DAYS` are deleted, but only after a newer one is safely stored. If backups stop working, the old ones stay.
- An account someone deletes is gone from the server at once, and from the last backup after `BACKUP_KEEP_DAYS` days.
- Google Drive keeps deleted files in its trash for 30 more days, and they count towards your 15 GB.
- The server can delete its own copies, so someone who takes over the server could too. Every month or two, download the newest copy to your own computer. It is encrypted, so it is safe to keep.

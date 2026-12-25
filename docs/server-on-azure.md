# Run the server on Azure

This takes an afternoon. You do not need to have run a server before. You need an [Azure for Students](https://azure.microsoft.com/free/students/) account and a Linux computer with a terminal.

Lines in grey boxes are typed into a terminal. You can copy a whole box at once. Replace words in CAPITALS with your own first.

**Already made the machine?** Check that ports 443 and 22 are its only open ones, then start at [step 4](#4-give-it-a-name). Sign in with the username you chose, if it is not `azureuser`.

The facts here were checked in December 2026 on the pages linked. Azure changes its screens and prices, so trust the portal over this guide.

## What it costs

| Item | Cost |
| --- | --- |
| B2ats v2 machine: 2 processors, [1 GB of memory](https://learn.microsoft.com/azure/virtual-machines/basv2) | [750 free hours a month for 12 months](https://azure.microsoft.com/free/students/), enough to run all the time |
| One 64 GB P6 disk | [Free for 12 months](https://learn.microsoft.com/en-us/answers/questions/1537977/free-vm-resources-for-students) |
| One public IP address | About $4 a month, taken from your credit |

That uses about $48 of the $100 credit in a year. Any other machine, disk or extra costs more.

Before you invite the whole college, ask Microsoft whether your student account may be used for that. The offer is meant for learning.

## 1. Set alerts before you spend anything

1. Sign in to the Azure portal at `portal.azure.com`.
2. See how much credit you have and when it ends, at `www.microsoftazuresponsorships.com/balance`. Put the end date in your calendar, with a reminder a month earlier.
3. Search for **Subscriptions**, open yours, then choose **Budgets** and **Add**. [Microsoft's guide](https://learn.microsoft.com/azure/cost-management-billing/costs/tutorial-acm-create-budgets) has pictures.
   - Amount: `100`. Reset period: **Annually**.
   - Alerts on **Actual** cost at `25`, `50` and `75` percent, which are $25, $50 and $75. Add your email address.

On a new account this can take up to 48 hours to appear. If your account does not offer budgets, look at the balance page on the first of every month. An alert only sends an email. It does not stop anything.

## 2. Find out where you may put the machine

Student accounts can use only a few regions, and the list differs per person.

1. In the portal, search for **Policy**, then open **Assignments**.
2. Open **Allowed resource deployment regions** and look at the parameter value. Those are your regions.
3. Pick the one closest to your college.

If the policy is not there, try a region. A wrong one is refused with `RequestDisallowedByAzure`, and nothing is charged.

## 3. Create the machine

1. Search for **Free services** in the portal. Find the virtual machine named **B2ats v2** and choose **Create**. If that button does nothing, which [others have seen](https://learn.microsoft.com/answers/questions/5548331/cannot-create-vm-from-azures-free-services), create a normal virtual machine with the same choices.
2. On **Basics**:
   - Resource group: create one, such as `openings`
   - Region: from step 2
   - Image: **Ubuntu Server 24.04 LTS, x64 Gen2**
   - Size: **Standard_B2ats_v2**. Not B2**p**ts, which is a different kind of processor.
   - Authentication type: **SSH public key**, and **Generate new key pair**. Username: `azureuser`
   - Inbound ports: **Allow selected ports**, with **HTTPS (443)** and **SSH (22)**. Leave HTTP (80) out.
3. On **Disks**: size **64 GiB (P6)**, type **Premium SSD (locally-redundant storage)**. Other sizes and types are charged.
4. On **Networking**: a new public IP address, **Standard**, static.
5. On **Management** and **Monitoring**: turn off auto-shutdown, backup, boot diagnostics and anything else that is optional.
6. Choose **Review + create**. If the region has no B2ats v2 left, go back and try another allowed one.
7. Download the private key when it is offered. This is your only chance.

Port 443 is for the app, and for getting its certificate. Port 22 is for you. The server does not use port 80. Never open any other, above all not 5432 or 8000.

**Let only yourself knock on port 22.** Open the machine in the portal, then **Networking** and **Network settings**. Click the rule for SSH, change **Source** to **My IP address**, and save. When your internet provider gives you a new address, signing in stops working until you do this again. If your address changes every day, leave the rule open: only your key gets in.

## 4. Give it a name

The app needs a name to have a certificate. The rest of this guide calls it `tracker.example.org`. Use yours wherever you see that.

On the machine's page in the portal, find **Public IP address** and write it down. Click it and check that it says **Static**. Otherwise it can change, and the name stops working.

**Choose one of these two:**

### Your own domain

If you own `example.org`, you can use `tracker.example.org` without disturbing anything else on that domain. Emails from an address at your own domain are also less likely to end up in spam.

1. Sign in where you bought the domain, and find its **DNS** settings, sometimes called DNS records or zone.
2. Add one record:

   | Field | Value |
   | --- | --- |
   | Type | `A` |
   | Name or Host | `tracker`, only the part before your domain |
   | Value or Points to | the public IP address |
   | TTL | the default |

3. If your domain is at Cloudflare, set the record to **DNS only**, the grey cloud. The certificate cannot be made through their proxy.
4. Do not add an `AAAA` record. If the domain already has a `CAA` record, add another one that allows `letsencrypt.org`.

[Microsoft's page about it](https://learn.microsoft.com/en-us/azure/virtual-machines/custom-domain)

### A free name from Azure

1. On the machine's page, open **Properties**. Under **Public IP address\DNS name label**, choose the address.
2. Enter a label such as `openings-YOURCOLLEGE`, and save.

Your server's name is then the label, the region and `cloudapp.azure.com`, like `openings-YOURCOLLEGE.REGION.cloudapp.azure.com`. The machine's page shows it under **DNS name**. [Microsoft's page about it](https://learn.microsoft.com/azure/virtual-machines/create-fqdn)

### Check it

On your own computer:

```sh
getent ahostsv4 tracker.example.org
```

It should print your public IP address. A new record usually works within an hour, but can take up to two days. You can do steps 5 to 8 in the meantime. **Do not start the server in step 9 before this works,** because the certificate service stops answering for a while after a few failed tries.

## 5. Sign in to the server

On your computer, with the key you downloaded:

```sh
mkdir -p ~/.ssh && mv ~/Downloads/YOUR_KEY.pem ~/.ssh/openings.pem
chmod 400 ~/.ssh/openings.pem
ssh -i ~/.ssh/openings.pem azureuser@PUBLIC_IP_ADDRESS
```

Say yes to the question about the fingerprint. The commands from here on are typed on the server, unless this guide says otherwise. To leave it, type `exit`.

Keep a copy of that key file in your password manager. If you lose it, the portal can [set a new one](https://learn.microsoft.com/troubleshoot/azure/virtual-machines/troubleshoot-ssh-connection), under **Help** and **Reset password**.

If nothing happens and it says "Connection timed out", the rule for port 22 does not allow the address you are at now. See the end of step 3.

Check that nobody can sign in with a password. This must print `passwordauthentication no`:

```sh
sudo sshd -T | grep -i ^passwordauthentication
```

## 6. Prepare the machine

**Updates that install themselves.** The second command makes the server restart at 3:30 in the morning, Indian time, when an update needs it. The app starts again by itself.

```sh
sudo apt update && sudo apt upgrade -y && sudo apt install -y unattended-upgrades
printf 'Unattended-Upgrade::Automatic-Reboot "true";\nUnattended-Upgrade::Automatic-Reboot-Time "22:00";\n' \
  | sudo tee /etc/apt/apt.conf.d/60openings
sudo reboot
```

Wait a minute and sign in again. [Ubuntu's page about it](https://documentation.ubuntu.com/server/how-to/software/automatic-updates/)

**Swap.** With 1 GB of memory, the server needs a file on disk to move things to when memory runs short. Building the app fails without it.

```sh
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h
```

The last command should show 2.0Gi of swap.

**Docker.** These are the commands from [Docker's page for Ubuntu](https://docs.docker.com/engine/install/ubuntu/). Do not use Ubuntu's own `docker.io` package or the snap.

```sh
sudo apt update
sudo apt install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "$VERSION_CODENAME")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

Check it. This should print "Hello from Docker!":

```sh
sudo docker run --rm hello-world
```

Docker opens its ports past Ubuntu's own firewall, `ufw`. That is why this guide uses Azure's port list instead.

## 7. Get the app and make its settings

```sh
sudo git clone https://github.com/nidheerakesh/early-bird.git /opt/early-bird
cd /opt/early-bird/deploy
sudo ./setup tracker.example.org
```

Put your own name in the last line, without `https://`. This makes `.env`, with new passwords in it. Only the administrator of the machine can read it.

**Do this now:** run `sudo grep RESUME_KEY .env` and save that line in your password manager. If it is lost, every resume is lost.

Then open the file with `sudo nano .env`. Save with Ctrl+O and Enter, and leave with Ctrl+X. Every line has an explanation. Set:

- `ALLOWED_EMAIL_DOMAIN` to your college's email domain, without the `@`
- `ADMIN_ALERT_EMAIL` to your own address
- the email settings, from the next step

## 8. Connect an email service

People need an emailed code to sign up, so this has to work first. Azure [blocks port 25](https://learn.microsoft.com/azure/virtual-network/troubleshoot-outbound-smtp-connectivity) and allows port 587, which the app uses.

**If you have no domain name of your own,** use a new Gmail account made just for sending. Gmail stops at [500 emails a day](https://support.google.com/mail/answer/22839), which is enough for a morning email to 200 people.

1. Create the account, and turn on **2-Step Verification** in its security settings.
2. Make an app password at `myaccount.google.com/apppasswords`. [Google's help page](https://support.google.com/accounts/answer/185833) says what to do if that page is missing.
3. In `.env`:

   ```
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USER=YOUR_NEW_ACCOUNT@gmail.com
   SMTP_PASSWORD='THE APP PASSWORD'
   MAIL_FROM=YOUR_NEW_ACCOUNT@gmail.com
   ```

**If you have a domain name,** a sending service is less likely to end up in spam. [Brevo](https://www.brevo.com/free-smtp-server) sends 300 emails a day for free. You add a few records to your domain to prove it is yours, and ask them to turn on SMTP. Their settings page shows the host, user and password to enter. `MAIL_FROM` must be an address at your domain.

Do not use your own Gmail account or your college one. If the password leaks, so does your mailbox.

Test it. This sends an email to `ADMIN_ALERT_EMAIL` straight away:

```sh
cd /opt/early-bird/deploy
echo "It works." | sudo ./notify "Test" -
```

## 9. Start it

```sh
sudo docker compose up -d --build
sudo docker compose ps
```

The first start takes several minutes. In the list, `postgres`, `api`, `worker` and `caddy` should say `healthy`. `migrate` is not in the list, because it does its work and stops.

See whether the certificate has arrived. This should print a line within a minute or two:

```sh
sudo docker compose logs caddy | grep "certificate obtained"
```

It comes from [Let's Encrypt](https://letsencrypt.org/docs/challenge-types/), which checks over port 443 that the name is yours. It is renewed by itself.

From your phone, off the college network, open `https://tracker.example.org/api/health`. You should see the app's name, and a padlock. Type the `https://` too. Without it, some browsers try port 80, where nothing answers. If it does not work:

| What you see | What to try |
| --- | --- |
| Nothing, until the browser gives up | Port 443 is not open in Azure, or the name points to another address. Repeat the check in step 4. |
| A certificate or connection error | `sudo docker compose logs caddy \| grep error`. Usually the name does not point here yet, `SERVER_NAME` in `.env` has a typing mistake, or the name goes through a proxy. Correct it, run `sudo docker compose up -d`, and give it an hour. Restarting again and again makes the wait longer. |
| `api` is not healthy | `sudo docker compose logs migrate api` |
| "Run ./setup first" | You are not in `/opt/early-bird/deploy`, or step 7 is not done |

## 10. Make yourself an admin

```sh
sudo docker compose exec api python -m app.cli create-admin YOU@COLLEGE_DOMAIN
```

It asks for a password of 10 or more characters. Then sign in with [the app](install-app.md). The same command makes an existing user an admin, and you can also do that in the app.

## 11. Set up backups

Do not skip this, and do not leave it for later. [backups.md](backups.md) takes about half an hour. It also turns on the daily check that emails you when something is wrong.

## 12. The mailbox for job alerts

Openings from LinkedIn, Naukri, Internshala, Devpost and Unstop arrive as alert emails that users forward to one shared Gmail account. Leave this out if you do not need it yet.

> **It must be a new account that is used for nothing else.** Every 15 minutes the server reads and deletes **everything** in its Inbox and Spam, and then empties its Trash. Never use your own account, or the one from step 8. Nothing deleted this way can be brought back.

1. Make another new Gmail account.
2. Turn on 2-Step Verification and make an app password, as in step 8.
3. In Gmail on the web, signed in to the new account, choose the gear, **See all settings**, then **Labels**. Under **System labels**, tick **Show in IMAP** for **Trash** and **Spam**. Without Trash, the server cannot delete emails for good, and they pile up in All Mail. Without Spam, it misses alerts that Gmail took for spam.
4. In `.env`, set `ALERT_MAILBOX` to the address and `ALERT_MAILBOX_PASSWORD` to the app password, in single quotes.
5. Start it, wait a minute, and look for complaints:

   ```sh
   sudo docker compose up -d
   sudo docker compose logs --since 5m worker
   ```

   If the sign-in is refused, `ADMIN_ALERT_EMAIL` also gets an email. If Trash is not shown, the log says so.

The app then shows each user their own forwarding address and how to set it up. If you change that account's Google password, its [app passwords stop working](https://support.google.com/accounts/answer/185833), and you need a new one.

## 13. Turn on sources

The list stays empty until you do. [sources.md](sources.md) explains the check that each one needs first.

## Looking after it

**Update the app** when there is a new release. Back up first.

```sh
cd /opt/early-bird
sudo systemctl start openings-backup
sudo git pull
cd deploy
sudo docker compose up -d --build
sudo docker image prune -f
```

Compare `.env.example` with your `.env` afterwards, in case there is a new setting: `sudo git diff ORIG_HEAD -- .env.example`.

**Once a month:**

```sh
sudo apt update && sudo apt upgrade -y    # also updates Docker, which does not update itself
systemctl --failed                        # should list nothing
sudo docker stats --no-stream             # memory of each part, against its limit
free -h                                   # if much of the swap is in use, memory is too tight
```

Look at your credit, too.

**Restart or stop:** `sudo docker compose restart`, `sudo docker compose down`. Never add `-v` to `down`. That deletes the database and every resume.

**Logs:** `sudo docker compose logs --tail 100 api worker`.

**A new main version of Postgres** cannot read the old one's files, so changing the number in `compose.yaml` is not enough. Make a backup and [check it](backups.md#check-a-copy-without-changing-anything). Then run `sudo docker compose down`, delete the old database with `sudo docker volume rm openings_database`, change the version, run `sudo docker compose build`, and [restore](backups.md#restore).

**If 1 GB is not enough,** try fewer sources first. Then resize the machine to B2als v2 with 4 GB in the portal, under **Size**. That is not free. The portal shows the price for your region before you agree. It can empty the credit in a few months. Afterwards, raise the `mem_limit` lines in `compose.yaml`.

## When the credit runs low, or the year ends

When the credit is used up or 12 months have passed, [Azure turns off the subscription](https://learn.microsoft.com/azure/cost-management-billing/manage/azurestudents-subscription-disabled), and your server with it. Microsoft says a disabled subscription is deleted for good [after 1 to 90 days](https://learn.microsoft.com/azure/cost-management-billing/manage/subscription-states), so do not count on getting anything back.

When you get the $50 alert, or two months before the end date:

1. Find out what is costing money, on the balance page under **Usage**. It should be only the IP address. Delete anything else you do not recognise.
2. If you are still a student, renew the offer. [Microsoft says](https://azure.microsoft.com/free/students/) you can do so each year. The free machine hours are for 12 months, so check in the portal whether they start again.
3. [Check that your backup can be restored](backups.md#check-a-copy-without-changing-anything), and download the newest copy to your computer.
4. You can also ask Azure to turn the account into a paid one. Then a card is charged for everything that is not free, so set a budget first.
5. If you cannot renew, move before the end date. Any Linux machine with 1 GB of memory and Docker will do: [restore on a new server](backups.md#restore). Tell users the new address.
6. Tell users early if the server will go away, so they can export their data in the app.

To shut down for good, delete the resource group in the portal. That removes the machine, the disk and the IP address, and stops all charges.

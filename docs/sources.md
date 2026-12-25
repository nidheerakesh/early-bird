# Where openings come from

An admin manages sources in the app, under **Admin**, then **Sources**. A new server has the starting sources in its list. Those that read a website or a search service are all turned off, and stay off until you have checked the live site yourself. Only the alert emails are on from the start, and they do nothing until you set up [the mailbox](server-on-azure.md#12-the-mailbox-for-job-alerts).

## Before you turn a source on

The notes on each source came from saved copies of the sites, made between October and December 2026. Sites change, so repeat both checks:

1. **robots.txt.** Open the site's address with `/robots.txt` after the domain, for example `https://jobs.example/robots.txt`. Find the group for `User-agent: *`. If a `Disallow` line covers the page the source reads, leave the source off. If the file cannot be opened, leave it off too.
2. **Terms.** Find the terms of use, usually linked at the bottom of the site. Look for words like "automated", "scrape", "robot" and "crawl". If they forbid it, leave the source off. If you are unsure, ask the site.
3. In the app, press **Edit** on the source. Enter today's date under **Terms checked on** and what you found under **Terms note**. Then turn it on.
4. The next morning, look at **Scan history** to see whether it worked.

The server reads robots.txt again on every scan. It pauses a source that has started to block the page and emails the admin.

Known cases:

| Source | What to know |
| --- | --- |
| Outreachy | robots.txt could not be read. Off until it can. |
| Unstop | robots.txt allows the pages, but the terms could not be read. Off until they are. |
| Adzuna | Leave it off. Its terms ask for a commercial licence for an app like this one. See [below](#adzuna). |
| LFX Mentorship | The page that is read is on another site than the one checked. Its robots.txt needs a first check. |
| Kaggle, Codeforces, MLH | The terms still need a first check. |
| LinkedIn, Naukri, Internshala, Devpost | The server never opens these sites. Openings come only from alert emails that users forward. |

## Add a company's jobs

Many companies publish their openings through Greenhouse or Lever. Adding one takes no code.

1. Open the company's careers page and click a job. Look at the address:
   - `boards.greenhouse.io/examplecompany/...` or `job-boards.greenhouse.io/examplecompany/...` means Greenhouse
   - `jobs.lever.co/examplecompany/...` means Lever
2. The short name is the part after the first slash, here `examplecompany`.
3. In the app, add a source, choose Greenhouse or Lever, and enter the short name.
4. Do the checks above, then turn it on.

Only openings in India or remote, in the fields the app covers, are kept.

## Add an alert sender

For a site that sends job alerts by email, add a source of the alert email kind with the domain the emails come from. It only works for senders whose emails the server knows how to read: LinkedIn, Naukri, Internshala, Devpost and Unstop. An opening from an alert is shown only to the person who forwarded it.

Any other website needs its own small reader, which means writing code. Users can suggest one in the app.

## Keys for search services

These go in `.env` on the server, never in the app or the repository. After editing, run `sudo docker compose up -d` in the `deploy` folder. A source without its key is skipped.

### JSearch

It finds jobs that Google for Jobs collects from many sites.

1. Sign up at `app.openwebninja.com`. [Their guide](https://www.openwebninja.com/help/get-an-api-key) says no card is needed. A key bought through RapidAPI is a different one and will not work here.
2. Open JSearch and subscribe to the free Basic plan. Check its monthly limit there: it was 200 requests when this project was planned.
3. Copy the key into `JSEARCH_API_KEY`.

### Adzuna

**Keep this source off.** Adzuna's [terms](https://developer.adzuna.com/docs/terms_of_service) say that showing its listings behind a login needs a commercial licence, and people sign in to see this app's list. Only turn it on if Adzuna has told you in writing that you may. Their terms also ask for an "Adzuna" label with a link on each listing.

If they agree:

1. Register at [developer.adzuna.com](https://developer.adzuna.com/signup).
2. Copy the two values into `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`.

### Kaggle

1. Sign in to Kaggle and open the API part of your account settings, at `www.kaggle.com/settings`.
2. Under **Legacy API Credentials**, choose **Create Legacy API Key**. A file called `kaggle.json` is downloaded. The newer kind of token does not work here.
3. Copy `username` from that file into `KAGGLE_USERNAME` and `key` into `KAGGLE_KEY`. Then delete the file.

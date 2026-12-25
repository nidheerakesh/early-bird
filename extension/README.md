# Chrome extension

Fills in application forms on Greenhouse, Lever and Google Forms from your saved profile, answers and resumes. You check the form and send it yourself. The extension never does.

## Install it in Chrome

1. Get the folder. Either unpack the zip with `chrome` in its name from a release, or build it (below) and use `extension/dist`. Keep the folder: Chrome reads the extension from there every time.
2. Open `chrome://extensions` and turn on **Developer mode** at the top right.
3. Choose **Load unpacked** and pick the folder.
4. Click the extension's icon. Enter your server's address, allow it when Chrome asks, and sign in. Accounts are made in the desktop app.

To update, replace what is in the folder and press the round arrow on the extension's card.

## Use it

1. Open the application form itself, then click the extension's icon.
2. Choose a resume. If the label of another one fits the role better, the extension says so and why.
3. Press **Fill this form**. The summary shows what was filled, what needs a look and what is missing. The same notes are on the page.
4. Check everything, fill in the rest, and send the form.
5. Click the icon again and press **I submitted it**. Check the organisation, role and resume, then press **Record it**. Only then does the application appear in your list.

A form with several pages has to be filled page by page.

## What it will not do

- Send a form, press a button or a link, or press a key such as Enter.
- Answer questions about gender, caste, disability, age and the like, or tick consent boxes, declarations, signatures and captchas. It marks them "For you to answer", even if you saved an answer.
- Guess. It fills a field only when it is certain what the field asks. A saved answer to a nearly identical question is filled and marked "Check this". Anything less certain is left empty with a note.
- Change what you typed.
- Work on LinkedIn, whose rules do not allow it.

## Permissions

| Permission | Why |
| --- | --- |
| `activeTab` | To read and fill the page you are on, only after you click the icon, and only until you leave that site |
| `scripting` | To put the filling script into that page. Nothing runs in a page before you press Fill, except a look for a Greenhouse frame on a company page whose address has a Greenhouse job number |
| `storage` | To remember your server's address and your sign-in. Scripts in web pages cannot read it |
| Your server's address | Asked for when you connect. Chrome's permission covers the host on every port, but the extension talks only to the exact address you entered |
| A Greenhouse address | Asked for only when a company shows its Greenhouse form inside its own page. Chrome keeps it until you remove it under **Details → Site access** |

The manifest lists `https://*/*` as *optional*, because your server can be anywhere. Chrome grants none of it at installation.

## Build and test

```sh
cd extension
npm ci
npm run build   # dist/ to load unpacked, and a zip in release/ (needs the zip command)
npm run dev     # dist-dev/, which also accepts a server on http://localhost
npm test        # everything that needs no browser
npm run e2e     # the built extension in a real Chromium, with made-up forms and a made-up server
```

`npm run e2e` needs `openssl` and Playwright's Chromium (`npx playwright install chromium`), or another Chromium in `CHROMIUM_PATH`. `SHOTS=folder` saves pictures of every screen. To run the main path against a real server as well, see the top of `e2e/real-server.test.ts`.

The name comes from `branding.json`, the colours from `desktop/src/styles.css` and the icons from the desktop app.

## How it is put together

- `src/background/` holds the sign-in, talks to the server and decides what goes into which field. `off-limits.ts` lists what is never filled, `matcher.ts` matches labels to profile details, `answers.ts` finds saved answers.
- `src/content/` runs in the page. It describes the questions and carries out the steps it is given. It never sees the sign-in or the whole profile. `act.ts` is the only file that acts on a page, and it refuses buttons and links.
- `src/popup/` is the window behind the icon. It asks the background for everything.
- `src/shared/sites.ts` is the one list of supported sites.

## Add a platform

1. Read the site's terms. Do not add one that forbids tools like this.
2. Add its exact host names to `src/shared/sites.ts`, and its name to `PLATFORM_NAMES`.
3. For ordinary HTML forms, write a `PlatformReader` in `src/content/platforms/`: where the form is, what surrounds one question, and where its label is. `lever.ts` is a short example. Add it to `READERS` in `src/content/session.ts`. If the page draws its own controls, write a function that returns questions, as `google-forms.ts` does.
4. If the site uses fixed field names, add them to `PLATFORM_FIELDS` in `src/background/matcher.ts`.
5. Say in `src/shared/canonical.ts` which address is recorded and which page is shown after sending, and in `src/shared/page-title.ts` how to read its title.
6. Make up a form in the same shape under `test/forms/`, with `example` domains and invented people. Never save a copy of a real page. Add it to `test/page.ts` and both sets of tests, including the ones that prove nothing is sent.

## Not confirmed on live forms

The forms in the tests are made up from what is known of each platform's pages. The build machine cannot open the real sites, so check these by hand, without sending anything:

- **Greenhouse:** the newer and older layouts, the EU addresses, the resume upload, and a form inside a company's page. Such a page is recognised only if its address has `gh_jid`. Location is left to you, because the page looks places up as you type.
- **Lever:** the custom questions, the resume upload, and what Lever itself fills in from the resume. Location is left to you here as well.
- **Google Forms:** drop-down lists, grids, and dates. File questions always need you: the extension offers the resume as a download.
- The page shown after sending on Greenhouse (`/confirmation`) and Lever (`/thanks`).
- Chrome's own permission question. The browser tests grant it beforehand, because nobody can answer it there.

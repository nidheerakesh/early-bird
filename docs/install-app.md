# Install the app

The app runs on 64-bit Linux. You also need the address of your college's server, from whoever runs it.

## 1. Download it

Open the [releases page](https://github.com/nidheerakesh/early-bird/releases) and take the newest version. If the page is empty, nothing has been released yet.

- **Ubuntu, Debian, Linux Mint and similar:** the file ending in `.deb`
- **Any other Linux:** the file ending in `.AppImage`

Take `SHA256SUMS` too. It lets you check that the download arrived whole. In the folder with both files, run:

```sh
sha256sum --check --ignore-missing SHA256SUMS
```

It should say `OK` after the file's name.

## 2. Install it

**The .deb.** Put your file's name in place of this one:

```sh
sudo apt install ./EarlyBird_0.1.0_amd64.deb
```

The app is then in your applications menu. To remove it, run `sudo apt remove` with the package name that the command above printed.

**The AppImage.** Nothing is installed. Allow the file to run, then start it:

```sh
chmod +x EarlyBird_0.1.0_amd64.AppImage
./EarlyBird_0.1.0_amd64.AppImage
```

If it complains about FUSE, install it with `sudo apt install libfuse2t64` (`libfuse2` on older systems), or use your distribution's own name for that package.

## 3. First start

1. Enter the server's address. It starts with `https://`, and the app accepts nothing else.
2. Sign up with your college email address. A six-digit code arrives by email. Look in spam if it does not.
3. Fill in your batch year, branch and semester. The list uses them to hide what you cannot apply for. "Show all" brings those back.

Your sign-in is kept in your system's keyring, such as GNOME Keyring or KWallet. If the app says it cannot find one, install `gnome-keyring` and sign in to your desktop again.

Without internet, the app shows the lists from the last time it was connected. Changes need a connection.

## 4. The Chrome extension

It fills in application forms on Greenhouse, Lever and Google Forms from your saved details. It never presses submit.

1. Download the file with `chrome` in its name from the same release, and unpack it into a folder you will keep. Chrome reads it from there each time.
2. Open `chrome://extensions` in Chrome and turn on **Developer mode** at the top right.
3. Choose **Load unpacked** and pick that folder.
4. Click the extension's icon and sign in to the same server.

To update it, replace what is in the folder and press the round arrow on its card in `chrome://extensions`.

## Updates

If the release was signed, the app offers new versions by itself and checks the signature before installing. Otherwise, download the new file and install it the same way. Your data stays.

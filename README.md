# DropLipi

Share files and folders by link, QR code or a direct browser connection. Choose temporary cloud storage when the sender needs to go offline, or transfer directly while both devices are connected.

![DropLipi Direct P2P showing the sender and pairing steps](docs/direct-p2p.png)

## Quick start

- **Windows app** · Download and extract the [source ZIP](https://github.com/shivam-web-developer-01/droplipi/archive/refs/heads/main.zip). With Python 3.12 installed, double-click **Start DropLipi.cmd**. Leave the console running.
- **Portable browser page** · Run `python -B direct.py` in the source folder, then open `dist/DropLipi-Direct.html` in Chrome or Edge on both computers. No web hosting or browser extension is needed.
- **Receiving a Gofile link** · Open the link in a browser and choose Download. The sender can switch off once the upload has been confirmed.

DropLipi has no 30-day expiry. Gofile's free traffic allowance and the lifetime of a particular shared file are separate. See [limits and privacy](#limits-and-privacy).

## Direct P2P over the internet

1. Open **Direct P2P** in the app on both PCs. Alternatively open **DropLipi-Direct.html** in desktop Chrome or Edge on each PC. Both users need a trusted copy. The portable file contains the application and its libraries. It contains no share or preselected files.
2. In **Send files**, choose a file, multiple files or a folder. Check the selection and press **Create pairing code**. Send the code or the saved QR image privately to your recipient.
3. In **Receive**, paste the code or select **Read a saved QR image**. Press **Connect to sender**. The optional app link opens the receiver's own local installation at port 47851. It requires DropLipi running there. If the port is busy or you are using the portable file, use the code inside Receive.
4. Compare the six digits over a trusted call. The sender should approve only a match. The receiver chooses a destination. For folders, DropLipi creates a new subfolder with a random suffix inside the chosen destination.
5. Keep both tabs and devices awake until complete. Use **Pause** as needed. If interrupted, keep both tabs open, reconnect from the receiver, compare the new digits, approve and resume. If pairing itself was lost, reconnect the sender first. Reloading a tab or shutting down loses the live session and unfinished file. Files already closed remain saved.

The desktop browser path streams to disk in 1 MiB writes with a bounded in-flight window. A browser without a file picker can accept one file up to 64 MiB in memory. Folder transfer requires the desktop directory picker. The sender can select up to 100,000 files per batch. Empty directories are skipped. The browser and operating system may impose additional file size, filename, temporary storage or disk limits. The receiver should use a suitable filesystem and allow enough free space. A 1 TB transfer at a steady 100 Mbps takes at least about 22 hours before overhead. Keep the original until the recipient checks the copy.

This mode uses [PeerJS Cloud](https://peerjs.com/client/faq) for connection setup and [Cloudflare STUN](https://developers.cloudflare.com/realtime/sfu/get-started/connection-patterns/) for address discovery. They see connection metadata and the other peer may see your IP address. File data travels through a direct WebRTC data channel. The confirmation number is derived from the two connection fingerprints. No TURN relay is configured. Restrictive NATs, VPNs or firewalls may prevent a direct path. See [WebRTC connection limits](https://webrtc.org/getting-started/turn-server). A pairing code is temporary and has no cloud copy. Provider availability and network speed are outside the app's control.

## Pehle ye try karo

1. Windows package mein **DropLipi.exe** double-click karo. Source folder mein Python 3.12 ke saath **Start DropLipi.cmd** bhi chala sakte ho.
2. Browser mein **Online** select karo. **Choose files** ya **Choose folder** se apni test file chuno. Selection check karo.
3. Permission box tabhi tick karo jab aap in files ko Gofile par share karna chahte ho. **Upload & create link** dabao.
4. **Upload complete** dikhne ke baad **Copy link** ya **Save QR** karo. Uske baad sender PC band kar sakte ho. Receiver link khole ya QR scan kare aur Gofile par Download dabaye.
5. Transfer ke baad app band karne ke liye console mein Ctrl+C dabao. Sirf browser tab close karne se app chalta rahega.

**Same Wi-Fi** mein data seedha PC se receiver par jata hai. Dono devices ek trusted private network par rakho. PC ko sleep hone se bachao. Windows firewall private networks ke liye permission maang sakta hai. VPN laga hua hai to correct local address choose karo. **Stop sharing** se link aur active download dono band ho jayenge.

**Link to QR** mein existing HTTPS link paste karo. Pehle se online stored file dobara upload nahi hogi. Original sharing permissions apply hongi.

## Limits and privacy

| Method | Where the data goes | Availability |
| --- | --- | --- |
| Online | Direct HTTPS upload to a temporary public Gofile folder | Independent of the sender after confirmation, subject to Gofile retention and traffic limits |
| Direct P2P | Browser to browser over WebRTC | Both devices must stay connected. No stored online copy |
| Same Wi-Fi | Direct HTTP on the selected private IPv4 address | Until the app stops, the PC disconnects or sharing is stopped |
| Link to QR | A QR is generated locally using the supplied URL | Depends on the original link |

- Anyone with a Gofile link can download the shared material. This is a third-party service. Only send content you can distribute. Avoid private documents and passwords. Clearing the screen does not remove a cloud upload. Save the link before quitting. There is no built-in cloud history or remote deletion.
- Gofile lists 100 GB traffic per 30 days on its free tier. This is a traffic allowance. Its [FAQ](https://gofile.io/faq) describes 10 days of inactivity for free storage. Active downloads can keep a file available longer, with no guaranteed retention period. Interrupted cloud uploads restart from zero, and confirmation can fail even if the provider received data. See [Gofile plans](https://gofile.io/premium), [terms](https://gofile.io/terms) and [API](https://gofile.io/api).
- On the first successful upload the desktop app saves the Gofile guest token as a local text file under %LOCALAPPDATA%\DropLipi\gofile.guest. Keep this token private. New uploads reuse the account in separate public folders. Treat the computer's user account as trusted.
- The Wi-Fi receiver uses an unguessable URL over unencrypted HTTP. Use only a trusted network. The browser or download manager must support HTTP range requests for resume. The same running link and unchanged source file are required. Guest Wi-Fi isolation can block device-to-device transfers.
- For Online and Same Wi-Fi, single files stream in 1 MiB chunks. Multiple files and folders are packed as ZIP64 when needed, without compression. Online ZIP streaming uses no second full copy. Wi-Fi bundles use a temporary ZIP on the sender to support resume and require corresponding free disk space. Stop sharing before closing the console for cleanup. Forced exits can leave temporary folders under %TEMP%\DropLipi-*.
- Folder data uses memory proportional to the number of entries. Empty directories, hidden entries, links, some credentials and key file types are skipped. The dashboard lists at most 100 file names. Check the source folder yourself. Filters cannot identify all sensitive content. Keep source files unchanged during transfer.
- Internet upload speed, Wi-Fi speed, drive performance, available space, browser and provider limits determine actual throughput and size. There is no guaranteed free unlimited TB service.
- The dashboard only listens on loopback. The LAN server exposes just the selected download and its receiver page. The app does not use GitHub for file traffic, storage or QR generation. Keep private files outside the source tree.

## Running from source

Use Python 3.12 on Windows. File selection uses the native Windows Common Item Dialog. A QR encoder is vendored under vendor/qrcode with its [license](vendor/qrcode-LICENSE.txt). No Python package downloads are needed at runtime.

~~~powershell
python -B app.py
python -B direct.py
python -B -m unittest discover -s tests -v
~~~

To build a Windows executable and the standalone HTML page, use a Python environment with PyInstaller installed and run Build.ps1. The Windows build is unsigned. Only run software from a source you trust. The browser bundle includes peerjs 1.5.5, qrcode-generator 2.0.4 and jsQR 1.4.0 from npm. See the license files under web/lib and the notices in the portable page.

The tests use temporary synthetic data and a mock for the upload endpoint. They cover exact ZIP lengths with forced ZIP64, changes during sharing, consent, restricted dashboard access, multipart body length, token reuse, cancellation and local range requests. No network upload is part of these tests.

## Contributing

For a reproducible bug, include the transfer mode, operating system, browser version, approximate file size and steps using dummy data. Keep private files, pairing codes, credentials, network addresses and live share links out of reports. Run the tests above before proposing changes.

## License

DropLipi is available under the [MIT License](LICENSE). Copyright © 2026 [@shivam-web-developer-01](https://github.com/shivam-web-developer-01). Bundled dependencies retain their own notices in [vendor](vendor) and [web/lib](web/lib).

AZEC PC2 — KMBOX NET MOVEMENT EDITION
====================================

This is a new standalone movement client adapted from the uploaded Azec
2026.11.19 source's operator roster, profile backup schema and fractional
movement/stage arithmetic. It is not a rebuilt Qt Azec executable and is
not a modified driver. It does not install or load Interception.

SETUP (WINDOWS 10/11)
--------------------
1. Extract this entire ZIP on PC2. Do not run files directly inside the ZIP.
2. If needed, install Python 3.10+ with Tcl/Tk (the regular Windows Python
   installer includes Tcl/Tk by default). No pip packages are required.
3. Connect the KMBox USB device/output connection to PC1. Attach the real
   mouse to the appropriate USB host/input connection on the KMBox. Connect
   the KMBox and PC2 to the same wired LAN. Follow the box's labeling/manual.
4. Double-click Run-PC2.cmd on PC2. The program starts disconnected with
   movement off. No admin elevation or driver installer is required.
5. Enter the IPv4 address, destination UDP port and eight hexadecimal
   UUID/MAC characters shown on the box. Leave Local monitor port at 8888
   unless another program uses it. Click Connect.
6. If Windows requests firewall access, allow this Python program only on
   the trusted private LAN, not public networks. Do not turn off the firewall.
7. With the PC1 pointer centered, click Test movement and verify the pointer
   moves right and back on PC1. A UDP acknowledgment alone cannot establish
   that the physical pointer moved.
8. Move the physical mouse: the status display should show its real left and
   right button states. If no reports arrive, see Troubleshooting.
9. Open Movement profiles. Adjust the settings, then click Save profile &
   settings. Movement remains off until explicitly enabled.
10. For an authorized test, click Enable movement, then move the PC1 mouse
    with its left button released before holding it. The default gate also
    requires the right button. STOP or Escape on PC2 disables output.
    Edits, connection changes, and failed network operations disarm output.

PROFILE TRANSFER
----------------
In the original Azec, use Settings > Profile backup > Export backup. Copy the
JSON to PC2, then use Import Azec backup in this client. This imports the
active set's base movement, ADS delay, cutoff, stages, and independent
primary/secondary values for the matching operator names (71–78). It does
not import rapid fire, humanization, saved hotkeys, named profile-set library,
favorites, language/theme, or the companion phone interface. Older backups
leave omitted operators alone. The source JSON is never changed.

This program saves its own settings.json under %LOCALAPPDATA%\Azec-PC2
without touching the original Azec installation or profiles. No credentials
are prefilled. Device settings and profiles are saved only when you click Save.

TROUBLESHOOTING
---------------
* Timeout: confirm the IP, port and UUID on the box; check physical cable and
  the LAN/subnet. Do not substitute the PC1 or PC2 IP for the box IP.
* No physical reports: check the mouse is connected to the box, rather than
  directly to PC1. Allow inbound UDP for the selected monitor port on the
  private LAN. Some firmware versions differ in monitor behavior.
* If reports stop while the left button is held, output disarms within the
  500 ms stale-report window. If your firmware only transmits on changes,
  long stationary holds may stop early. This is intentional fail-closed
  behavior; real hardware verification is still needed.
* The second PC does not know which window is active on PC1. Explicit
  activation replaces the original foreground gate; output must be disabled
  before switching to unrelated PC1 applications.

LIMITATIONS AND VERIFICATION
----------------------------
Use only where automated movement is authorized. It can violate an online
game's rules. No compatibility, account-safety or anti-cheat guarantee is
made. This client does not alter USB identifiers, hide its traffic, inject
clicks, mask a physical button, or interact with another program's memory.
It does not copy the original Qt UI; this is a distinct Tkinter interface.

Python source syntax checks and 10 automated tests passed against a local
simulated KMBox on the authoring machine. These cover packet framing,
connection/movement acknowledgments, mismatched and absent replies, physical
button reports, release/stale disarming, profile migration, validation, stages,
and failure handling. Run them with: py -3 -m unittest -v test_pc2
Windows GUI behavior and a real box, USB output, firewall behavior, and
firmware compatibility have NOT been verified. The ZIP contains source and
a Windows launcher, not a compiled standalone EXE.

Protocol reference:
  https://github.com/kvmaibox/kmboxnet/tree/main/c%2B%2B_demo/NetConfig
  https://www.kmbox.top/wiki_doc/kmboxNet-en/site/
Original movement-profile source is licensed by the Azec authors
(see LICENSE-Azec.txt); modified versions cannot be sold under that license.

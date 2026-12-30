# <img src="docs/icon.svg" width="40" align="top" alt=""> PyLog3

Windows desktop app for real-time pressure logging and graphing with Additel 161 transducers. Stores
recordings in SQLite and exports to CSV/XLSX. Use it for pressure tests and calibrations, or as a chart recorder.

![PyLog3 logging a simulated 30,000 psi test](docs/screenshot.png)

*Simulated data.*

- Finds connected transducers by itself, including baud rate and unit
- Large live readout, statistics, rate of change and software tare
- Shows the decimals the transducer sends, and turns yellow, then red, near its rated pressure
- Flashes an alert at the rated pressure or above, and at -8 psi or lower
- Real-time plot with a hover readout
- Numbered recordings, each exportable to CSV or XLSX
- One-page PDF report with a graph and statistics
- Survives a cable unplug: reconnects and records the gap
- Adjustable, remembered layout that also fits half a screen
- Simulation Mode, so you can try everything without hardware
- One portable `.exe`, with its database beside it

> **Status: beta.** PyLog3 has been tested with one real ADT161 (firmware DPS-EX V00.00.00.13), at close to zero
> pressure. Check it against a trusted reference before relying on it. It is not a safety device: never use it
> as the only way to monitor a pressurized system.

## Install

Download the zip from the [Releases page](https://github.com/brody-robertson/PyLog3/releases), extract it to a folder you can write to (not
`Program Files`) and run `PyLog3.exe`. It needs 64-bit Windows 10 or 11, and no Python.

The `.exe` is not code-signed, so Windows SmartScreen may warn the first time.

## Try it without hardware

1. PyLog3 starts in **Simulation Mode** the first time, so just press **Connect**. A 0-30,000 psi test runs in a loop.
   It goes slightly above 30,000 psi after about a minute, and down to -12 psi at its end, to show both alerts.
2. Enter a test name and press **New Recording**. Logging starts at once.
3. Tick **Simulate faults** on the **Settings** tab before connecting to see timeouts and unplugs handled.

Simulated rows always have `SIMULATED` in the `source` column.

## Connect an Additel 161

1. Connect the module with its USB cable, and close any other program that uses it.
2. Untick **Simulation Mode** on the **Settings** tab. PyLog3 lists only the transducers that answer, by serial
   number. After plugging in another module, press **Scan Ports**.
3. Press **Connect**.

**The scan** asks every USB serial port for an Additel serial number at each baud rate the 161 supports. Other
equipment on a serial port receives that short question too, so unplug anything that should not. Bluetooth ports
are skipped.

**Read-only.** PyLog3 never sends a command that writes to the module, so it cannot change its zero, calibration,
address or baud rate.

**Units.** PyLog3 uses the unit the module sends with each reading. If a module does not report one, logging
stays off until you check the reading against a known pressure and confirm the unit on the Device tab.

**Hazardous areas.** Additel's datasheet says the intrinsically safe ADT161Ex keeps its ATEX conformity only with
its ADT226Ex or ADT227Ex. Do not use one with a PC in a hazardous area.

## The window

- **Layout.** Drag the line between the left and right halves to resize them. The current pressure and recording
  sections always share one width. The column edges in the tables can be dragged too. **Reset Column Sizes** on the
  Settings tab restores all default widths.
- **Half a screen.** Snap the window to one side of the screen, for example with Win+Left. Its parts rearrange to fit,
  and the tables scroll sideways. A narrow window remembers its own place for the line between the halves.
- **Decimals.** Pressures have as many decimals as the transducer sends: one if it reports 500.1, two if it reports
  500.12. In another unit they have just enough to show each step. Exports and reports do the same.
- **Colors.** The current pressure is red while it is negative. It turns yellow within 25% of the transducer's rated
  pressure, the top of its range, and red within 15%. On a 30,000 psi transducer, yellow starts at 22,500 psi and red at
  25,500 psi.
- **Alerts.** **EXCEEDING RATED PRESSURE** flashes across the window at the rated pressure or above, and
  **UNDERPRESSURE** at -8 psi or lower, whatever the transducer. An alert stops once the pressure has been back to
  normal for three seconds. It keeps flashing if the connection is lost meanwhile. The Messages tab notes when it began.
- **Limits.** They hold in every unit: PyLog3 converts them to the one shown. Tare does not move them, except that red
  for a negative pressure goes by the value shown. If the module does not report its range, nothing warns about its
  rated pressure.

## Recordings

- **New Recording** ends the current recording and starts logging into a new, numbered one. Pressed while logging, it
  switches between two readings, so nothing is lost. Statistics restart with each recording.
- Average, rate, sample count and elapsed time cover logged readings only. Minimum and maximum are always live.
- **Stop Recording / Resume Recording** pauses and continues the same recording. Unit and tare can be changed while
  stopped; every reading keeps the ones used at the time.
- Operator and notes are saved when the recording starts.
- A recording belongs to one module. A different module, or a restart of PyLog3, needs a new recording.
- To report or export, open the **Recordings** tab, click a recording (each shows its start date and time) and press one
  of the buttons. Windows then asks where to save the file, starting in the folder you used last.
  - **Create Report** for a one-page landscape PDF with the test details, a graph, and the maximum, minimum, average,
    start and end pressures. It opens when it is ready.
  - **Export CSV** or **Export XLSX** for every reading. The XLSX also has a sheet with the operator, notes and
    instrument details.
- Recordings can be reported and exported while logging.

## Your data

- Everything is stored in `PyLog3.db`, an SQLite file beside `PyLog3.exe`. To move to another PC, close PyLog3 and
  copy both files. Run from source, the database is in the project folder.
- **Back up `PyLog3.db`.** Do not open one database on two PCs at once, including through a sync service such as
  OneDrive: it can create conflicting copies.
- `raw_psi` is before tare. `pressure` = `raw_psi` - `tare_psi`, converted to `unit`. inH2O is at 4 C.
- Failed polls are rows with an empty pressure and a `GAP: ...` status.
- Readings are saved every half second. If the file stays locked for 15 seconds, logging stops with an alert.
- Settings and the app log are in `%APPDATA%\PyLog3`. PyLog3 does not use the internet.

## Run from source

Needs Windows and Python 3.14 (3.12 or later may work). Clone or download the repository, then in its folder:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```
```powershell
.\.venv\Scripts\python.exe -m pylog3
```

Run the tests, which open a PyLog3 window for a few seconds:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Test, build `dist\PyLog3.exe` and zip it for release:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

| Folder | Contents |
|---|---|
| `src/pylog3/core` | Units, statistics and plot history |
| `src/pylog3/drivers` | Additel 161 protocol and simulator |
| `src/pylog3/services` | Polling, SQLite storage, export and PDF reports |
| `src/pylog3/ui` | Dear PyGui window |

To support another instrument, write a class with the methods in `drivers/base.py` and create it in
`App.on_connect`. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Copyright (C) 2026 brody-robertson

PyLog3 is free software under the [GNU General Public License, version 3](LICENSE) only. It comes with no warranty.
Bundled components keep their own licenses: see [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).

PyLog3 is an independent project, not affiliated with or endorsed by Additel. "Additel" is a trademark of its
owner, used here only to say which hardware PyLog3 works with. The driver is based on Additel's published protocol
document and observed serial replies.

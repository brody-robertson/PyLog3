# Changelog

## 0.1.2 - 2026-12-30

- Drag the line beside the current pressure and cal event sections to change their width. The columns of the Live Data
  and Cal Events tables can be dragged too.
- The window's size and position and all column widths are remembered. **Reset Column Sizes** on the About tab restores
  the default widths.
- Pressures have as many decimals as the transducer sends, also in exports and reports.
- The current pressure turns yellow within 5,000 psi of the transducer's maximum, and red at or above it.
- The window opens fully above the taskbar.
- Simulation Mode goes just over 30,000 psi for a few seconds, to show the red warning.

To update from an older version, close PyLog3 and replace `PyLog3.exe`. Keep `PyLog3.db`, which holds your calibration
events.

## 0.1.1 - 2026-12-29

- PyLog3 has its own icon, on the program file, the window and the taskbar.

To update from 0.1.0, close PyLog3 and replace `PyLog3.exe`. Keep `PyLog3.db`, which holds your calibration events.

## 0.1.0 - 2026-12-28

First public release.

- Finds Additel 161 transducers on USB serial ports, with automatic baud rate and unit.
- One-page PDF report of any calibration event, with a graph and statistics.
- Live readout, statistics, software tare and a real-time plot.
- Calibration events stored in SQLite, with export to CSV and XLSX.
- Reconnects after a cable unplug and records the gap.
- Simulation Mode for use without hardware.

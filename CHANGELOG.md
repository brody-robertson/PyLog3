# Changelog

## 0.1.5 - 2026-12-30

- **EXCEEDING RATED PRESSURE** flashes across the window at the transducer's rated pressure or above, and
  **UNDERPRESSURE** at -8 psi or lower. An alert stops once the pressure has been back to normal for three seconds. The
  Messages tab notes when it began.
- The current pressure is red while it is negative.
- The limits for colors and alerts are converted to the unit in use.
- The simulated test goes slightly above 30,000 psi and ends with a dip to -12 psi, to show both alerts.
- The button that continues a stopped recording is now called **Resume Recording**.
- **Simulation Mode**, **Simulate faults** and **Reset Column Sizes** are on a new **Settings** tab. In Simulation Mode,
  the transducer box says so.

To update from an older version, close PyLog3 and replace `PyLog3.exe`. Keep `PyLog3.db`, which holds your recordings.

## 0.1.4 - 2026-12-30

- Cal events are now called recordings, because PyLog3 is also used for pressure tests and as a chart recorder. The
  buttons are **New Recording** and **Stop Recording**, and the tab is **Recordings**. Databases of older versions open
  as before.
- Exported files have the new name too: they start with `Recording0001`, and the first column in CSV and XLSX files is
  `recording`. It was `cal_event`.

To update from an older version, close PyLog3 and replace `PyLog3.exe`. Keep `PyLog3.db`, which holds your recordings.

## 0.1.3 - 2026-12-30

- The window can be as narrow as half a screen, so it can be snapped to one side. Its parts rearrange to fit, and the
  tables scroll sideways.
- The line between the left and right halves can be dragged further to both sides. A narrow window remembers its own
  place for it.
- Reports and exports are saved with the standard Windows Save As window, which starts in the folder used last. An
  existing file is replaced if you confirm it.
- The current pressure turns yellow within 25% of the transducer's maximum, and red within 15%.
- The reading under the mouse is shown beside it in the plot.

To update from an older version, close PyLog3 and replace `PyLog3.exe`. Keep `PyLog3.db`, which holds your calibration
events.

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

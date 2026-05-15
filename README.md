# AISC 360-22 Beam Bracing Calculator

PySide6 desktop calculator for AISC 360-22 Appendix 6.3 beam bracing.

The app covers:

- Lateral panel bracing: A-6-5 and A-6-6
- Lateral point bracing: A-6-7 and A-6-8
- Torsional point bracing: A-6-9 through A-6-12
- Continuous torsional bracing: A-6-9 through A-6-13

## Units

Use SI units in the app:

- `Mr`: kN-m
- `L`, `Lbr`, `ho`, `tw`, `bs`, `tst`: mm
- `E`: MPa
- `Iyeff`, `Iyc`, `Iyt`: mm^4
- lateral force output: kN
- lateral stiffness output: kN/mm
- torsional moment output: kN-m
- torsional stiffness output: kN-m/rad
- continuous torsional output: kN-m/m and kN-m/rad/m

The calculation engine uses consistent SI base units internally: N, mm, N-mm, MPa, and mm^4.

## Run

```powershell
python -m pip install -r requirements.txt
python app.py
```

If you want to use the bundled Codex Python directly:

```powershell
& "C:\Users\patai.f\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" -m pip install -r requirements.txt
& "C:\Users\patai.f\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" app.py
```

## Notes

This tool calculates required brace strength and stiffness only. Final design still needs engineering review of load combinations, brace anchorage, connection stiffness, support rotation restraint, and whether the member falls within the Appendix 6.3 applicability limits.

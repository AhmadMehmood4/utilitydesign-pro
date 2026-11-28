# Design limitations (Phase 2)

This is an **educational, preliminary** design for a **hypothetical** site. It is not a professionally approved, sealed or construction-ready design. No professional engineer has reviewed or approved it.

1. **Site and system:** Cedar Ridge, feeders F-12 and F-14, the TS, the loads and the DER are fictitious. Coordinates are in a local engineering grid with no real-world location.
2. **Standards:** CSA C22.3 No. 1 (overhead), No. 7 (underground) and C235 (voltage) were not accessed (paywalled). NESC values are used as labelled PROXIES, and clearances are PLACEHOLDERS. **No compliance with any Canadian standard, utility standard or regulation is claimed.** O. Reg. 22/04 s.5 references CSA C22.3 No. 1-15 for overhead lines (REF-05).
3. **Electrical model:** balanced positive-sequence. No unbalance, harmonics, protection, voltage regulators or capacitor banks; constant-PQ loads; illustrative load shapes. No secondary (120/240 V) analysis.
4. **Planning criteria:** the 329.5 A planning limit is assumed. The ranking of the alternatives depends on it.
5. **Mechanical:** screening only. See `mechanical_methods.md`.
6. **Terrain:** flat baseline; the synthetic profile is illustrative only.
7. **BESS:** rule-based dispatch, deterministic outage case, no degradation trajectory, no economics.
8. **Equipment data:** ACSR basic properties are taken from Southwire literature. Cable, transformer and switchgear values are typical and need verification.
9. **Drawings:** conceptual framing; no utility construction standard is represented. SLD device ratings are voltage-class only, and settings are not determined.
10. **Software verification:** QGIS outputs were produced and checked with QGIS **3.34.4 (headless, Linux)**, not 3.44.15. DXF files were validated with ezdxf (parse plus audit) and rendered to PDF, but **were not opened in AutoCAD** by the developer.

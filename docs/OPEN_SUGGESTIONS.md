# Open Suggestions & Decisions Pending User Confirmation

Per project policy, please review and answer these items when convenient (reminders stay active until answered):

## 1. Jedi DualShock 4 Heavy Attack vs. Dodge Binding — RESOLVED
- **Context:** In the initial control spec, `Circle` was listed for both Heavy Attack (1-hit kill) and Dodge, while `Triangle` was unassigned.
- **Current Default Implemented:**
  - `Triangle` = Heavy Attack (1-hit kill)
  - `Circle` = Directional Dodge (with i-frames)
- **Resolution:** User confirmed keeping Triangle = Heavy Attack (1-hit kill) and Circle = Directional Dodge.

## 2. Clone Trooper DualShock 4 Roll vs. Crouch Binding — RESOLVED
- **Context:** `Circle` was listed for Crouch, and the follow-up message added Battlefront-style Dodge Roll on `Circle`.
- **Current Default Implemented:**
  - `Tap Circle (< 0.25s)` = Battlefront-style Directional Combat Roll
  - `Hold Circle (>= 0.25s)` = Toggle Crouch
  - *(Keyboard fallback: `Left Alt` = Roll, `Ctrl` = Toggle Crouch)*
- **Resolution:** User confirmed keeping Tap Circle (< 0.25s) = Combat Roll and Hold Circle (>= 0.25s) = Toggle Crouch.

## 3. Five Named-Clone Archives — RESOLVED
- **Files:** `clone-trooper-appo-phase2.zip`, `clone-trooper-dogma-phase2.zip`, `clone-trooper-hardcase-phase2.zip`, `clone-trooper-kix-phase2.zip`, `clone-trooper-tup-phase2.zip`
- **Resolution:** User confirmed players should be able to choose among all 6 501st Phase II Clone Trooper skins (Standard 501st, Appo, Dogma, Hardcase, Kix, and Tup). All 5 additional skins are being unpacked, integrated into the character customizer, verified, and queued for post-verification zip cleanup.

## 4. GitHub Repository Creation & Sync (`Luuke42/66`) — RESOLVED
- **Resolution:** User provided `https://github.com/Luuke42/66`. Remote `origin` updated to `https://github.com/Luuke42/66.git` and `main` (v1.0.0) synced to GitHub.

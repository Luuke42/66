# Open Suggestions & Decisions Pending User Confirmation

Per project policy, please review and answer these items when convenient (reminders stay active until answered):

## 1. Jedi DualShock 4 Heavy Attack vs. Dodge Binding
- **Context:** In the initial control spec, `Circle` was listed for both Heavy Attack (1-hit kill) and Dodge, while `Triangle` was unassigned.
- **Current Default Implemented:**
  - `Triangle` = Heavy Attack (1-hit kill)
  - `Circle` = Directional Dodge (with i-frames)
- **Question:** Keep this *Ghost of Tsushima*-style split, or prefer a different button assignment?

## 2. Clone Trooper DualShock 4 Roll vs. Crouch Binding
- **Context:** `Circle` was listed for Crouch, and the follow-up message added Battlefront-style Dodge Roll on `Circle`.
- **Current Default Implemented:**
  - `Tap Circle (< 0.25s)` = Battlefront-style Directional Combat Roll
  - `Hold Circle (>= 0.25s)` = Toggle Crouch
  - *(Keyboard fallback: `Left Alt` = Roll, `Ctrl` = Toggle Crouch)*
- **Question:** Keep tap-to-roll / hold-to-crouch, or invert them?

## 3. Five Preserved Named-Clone Archives
- **Files:** `clone-trooper-appo-phase2.zip`, `clone-trooper-dogma-phase2.zip`, `clone-trooper-hardcase-phase2.zip`, `clone-trooper-kix-phase2.zip`, `clone-trooper-tup-phase2.zip`
- **Status:** Intentionally kept untouched because all troopers must currently use the standard **501st Phase II** armor.
- **Question:** Should we leave them archived, delete them to save disk space, or integrate them later as optional squad-leader/officer skins?

## 4. GitHub Repository Creation & Sync (`Luuke42/order66`)
- **Status:** The fine-grained PAT in `Documents/luuke_access.txt` authenticated as `Luuke42`, but returned **HTTP 403** on `POST /user/repos` (missing `Administration: Read and write` / repo-creation permission). All milestone commits are safely saved locally on `main` with `origin` pointing to `https://github.com/Luuke42/order66.git`.
- **Action Needed:** Create an empty `Luuke42/order66` repository on GitHub (or grant repo-creation permission to the PAT) so `git push -u origin main` can sync everything.

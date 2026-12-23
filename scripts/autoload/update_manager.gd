extends Node
## In-app Windows self-updater powered by public GitHub Releases (Luuke42/66).
##
## Features:
## - Non-blocking update check against GitHub Releases latest endpoint (no auth required)
## - Streaming download to `<install_dir>/_update_staging/` with speed/stall tracking
## - SHA-256 verification (zip + per-file manifest) and Zip-Slip path traversal guard
## - Off-thread extraction via ZIPReader with binary presence validation
## - Safe PowerShell swap helper (`apply_update.ps1`) with PID wait, file-lock wait,
##   backup/rollback, shortcut + icon refresh, `_update_result.json`, and relaunch
## - Strictly disabled from overwriting files when running inside Godot Editor/CLI

signal state_changed(new_state: int, message: String)
signal check_finished(update_found: bool, info: Dictionary)
signal download_progress(downloaded_bytes: int, total_bytes: int, speed_bps: float)
signal update_failed(error_message: String)
signal post_update_notice(notice: Dictionary)

const GITHUB_OWNER := "Luuke42"
const GITHUB_REPO := "66"
const LATEST_RELEASE_URL := "https://api.github.com/repos/Luuke42/66/releases/latest"
const RELEASES_PAGE_URL := "https://github.com/Luuke42/66/releases"
const VERSION_FILE_PATH := "res://VERSION"
const EXE_NAME := "Order66_Win64.exe"
const PCK_NAME := "Order66_Win64.pck"
const STAGING_DIR_NAME := "_update_staging"
const BACKUP_DIR_NAME := "_update_backup"
const RESULT_FILE_NAME := "_update_result.json"
const STALL_TIMEOUT_SEC := 45.0

enum State {
	IDLE,
	CHECKING,
	UP_TO_DATE,
	UPDATE_AVAILABLE,
	DOWNLOADING,
	VERIFYING,
	EXTRACTING,
	APPLYING,
	ERROR,
}

var state: int = State.IDLE
var status_message: String = ""
var latest_release: Dictionary = {}
var last_update_result: Dictionary = {}

var _http_api: HTTPRequest = null
var _http_download: HTTPRequest = null
var _api_request_kind: String = "" # "check" or "manifest"
var _manifest_files: Array = []
var _manifest_zip_sha256: String = ""
var _staged_zip_path: String = ""
var _staging_dir: String = ""
var _worker_thread: Thread = null
var _dl_last_bytes: int = 0
var _dl_last_progress_time: float = 0.0
var _dl_speed_bps: float = 0.0
var _dl_emit_accum: float = 0.0
var _dl_sample_bytes: int = 0
var _dl_sample_time: float = 0.0
var _pending_quit_timer: float = -1.0


func _ready() -> void:
	_http_api = HTTPRequest.new()
	_http_api.name = "UpdateApiRequest"
	_http_api.use_threads = true
	_http_api.accept_gzip = false
	_http_api.max_redirects = 8
	_http_api.timeout = 20.0
	_http_api.request_completed.connect(_on_api_request_completed)
	add_child(_http_api)

	_http_download = HTTPRequest.new()
	_http_download.name = "UpdateDownloadRequest"
	_http_download.use_threads = true
	_http_download.accept_gzip = false
	_http_download.max_redirects = 8
	_http_download.timeout = 0.0
	_http_download.request_completed.connect(_on_download_completed)
	add_child(_http_download)

	if is_standalone_windows_install():
		var inst_dir := get_install_dir()
		remove_dir_recursive(inst_dir.path_join(STAGING_DIR_NAME))
		remove_dir_recursive(inst_dir.path_join(BACKUP_DIR_NAME))
		var res := consume_post_update_result(inst_dir)
		if not res.is_empty():
			last_update_result = res
			if str(res.get("status", "")) == "ok":
				status_message = "Updated to version %s." % str(res.get("version", get_local_version()))
			elif str(res.get("status", "")) == "rollback":
				status_message = "Update rollback restored v%s: %s" % [get_local_version(), str(res.get("error", "Unknown error"))]
			post_update_notice.emit(res)


func _exit_tree() -> void:
	if _worker_thread != null and _worker_thread.is_started():
		_worker_thread.wait_to_finish()
		_worker_thread = null


func _process(delta: float) -> void:
	if _pending_quit_timer > 0.0:
		_pending_quit_timer -= delta
		if _pending_quit_timer <= 0.0:
			_pending_quit_timer = -1.0
			get_tree().quit(0)
		return

	if state == State.DOWNLOADING and _http_download != null:
		var now := Time.get_ticks_msec() / 1000.0
		var downloaded := _http_download.get_downloaded_bytes()
		var total := _http_download.get_body_size()
		if total <= 0:
			total = int(latest_release.get("asset_size", 0))
		if downloaded > _dl_last_bytes:
			_dl_last_bytes = downloaded
			_dl_last_progress_time = now
		elif now - _dl_last_progress_time > STALL_TIMEOUT_SEC:
			_http_download.cancel_request()
			_cleanup_staging()
			_fail("Download stalled for over %d seconds." % int(STALL_TIMEOUT_SEC))
			return

		_dl_emit_accum += delta
		var dt_sample := now - _dl_sample_time
		if dt_sample >= 0.4:
			_dl_speed_bps = maxf(0.0, float(downloaded - _dl_sample_bytes) / dt_sample)
			_dl_sample_bytes = downloaded
			_dl_sample_time = now
		if _dl_emit_accum >= 0.1:
			_dl_emit_accum = 0.0
			download_progress.emit(downloaded, total, _dl_speed_bps)


# ==============================================================================
# PUBLIC API
# ==============================================================================

func get_local_version() -> String:
	if FileAccess.file_exists(VERSION_FILE_PATH):
		var f := FileAccess.open(VERSION_FILE_PATH, FileAccess.READ)
		if f != null:
			var txt := f.get_as_text().strip_edges()
			f.close()
			if not txt.is_empty():
				return normalize_version(txt)
	return normalize_version(str(ProjectSettings.get_setting("application/config/version", "1.2.3")))


func is_standalone_windows_install() -> bool:
	if OS.get_name() != "Windows":
		return false
	if OS.has_feature("editor"):
		return false
	var exe_file := OS.get_executable_path().get_file().to_lower()
	if exe_file.contains("godot"):
		return false
	return true


func get_install_dir() -> String:
	return OS.get_executable_path().get_base_dir()


func can_write_install_dir(dir_path: String = "") -> bool:
	var target := dir_path if not dir_path.is_empty() else get_install_dir()
	if target.is_empty():
		return false
	var probe := target.path_join(".o66_write_probe")
	var f := FileAccess.open(probe, FileAccess.WRITE)
	if f == null:
		return false
	f.store_string("ok")
	f.close()
	DirAccess.remove_absolute(probe)
	return true


func check_for_updates(manual: bool = false) -> void:
	if state in [State.CHECKING, State.DOWNLOADING, State.VERIFYING, State.EXTRACTING, State.APPLYING]:
		return
	if not manual:
		if DisplayServer.get_name() == "headless":
			return
		if OS.get_environment("ORDER66_DISABLE_AUTO_UPDATE") == "1":
			return

	_set_state(State.CHECKING, "Checking GitHub Releases for updates...")
	_api_request_kind = "check"
	var headers := PackedStringArray([
		"User-Agent: Order66-Game-Updater/%s" % get_local_version(),
		"Accept: application/vnd.github+json",
	])
	var err := _http_api.request(LATEST_RELEASE_URL, headers, HTTPClient.METHOD_GET)
	if err != OK:
		_fail("Could not start update check (error %d)." % err)


func start_download_and_install() -> void:
	if state != State.UPDATE_AVAILABLE:
		return
	if not is_standalone_windows_install():
		_fail("In-app install only runs in the standalone Windows build. Use GitHub Releases instead.")
		return
	var inst_dir := get_install_dir()
	if not can_write_install_dir(inst_dir):
		_fail("Install directory is not writable: %s" % inst_dir)
		return
	var download_url := str(latest_release.get("download_url", ""))
	if download_url.is_empty():
		_fail("Release does not contain a Windows package (.zip).")
		return

	_staging_dir = inst_dir.path_join(STAGING_DIR_NAME)
	remove_dir_recursive(_staging_dir)
	var mk_err := DirAccess.make_dir_recursive_absolute(_staging_dir)
	if mk_err != OK:
		_fail("Failed to create staging folder (error %d)." % mk_err)
		return

	_manifest_files.clear()
	_manifest_zip_sha256 = str(latest_release.get("asset_digest", "")).to_lower()
	var manifest_url := str(latest_release.get("manifest_url", ""))
	if not manifest_url.is_empty():
		_set_state(State.DOWNLOADING, "Fetching release checksums...")
		_api_request_kind = "manifest"
		var headers := PackedStringArray([
			"User-Agent: Order66-Game-Updater/%s" % get_local_version(),
			"Accept: application/json",
		])
		var err := _http_api.request(manifest_url, headers, HTTPClient.METHOD_GET)
		if err != OK:
			_begin_zip_download()
		return
	_begin_zip_download()


func cancel_download() -> void:
	if state != State.DOWNLOADING:
		return
	if _http_download != null:
		_http_download.cancel_request()
	if _http_api != null and _api_request_kind == "manifest":
		_http_api.cancel_request()
	_cleanup_staging()
	_set_state(State.UPDATE_AVAILABLE if bool(latest_release.get("is_newer", false)) else State.IDLE, "Download cancelled.")


func open_releases_page() -> void:
	OS.shell_open(RELEASES_PAGE_URL)


# ==============================================================================
# NETWORK & THREAD PIPELINE
# ==============================================================================

func _begin_zip_download() -> void:
	var asset_name := str(latest_release.get("asset_name", "Order66_Win64_update.zip"))
	if not is_safe_zip_entry(asset_name):
		asset_name = "Order66_Win64_update.zip"
	var download_url := str(latest_release.get("download_url", ""))
	_staged_zip_path = _staging_dir.path_join(asset_name)
	_http_download.download_file = _staged_zip_path
	_dl_last_bytes = 0
	_dl_sample_bytes = 0
	_dl_speed_bps = 0.0
	_dl_emit_accum = 0.0
	var now := Time.get_ticks_msec() / 1000.0
	_dl_last_progress_time = now
	_dl_sample_time = now

	_set_state(State.DOWNLOADING, "Downloading %s..." % asset_name)
	var headers := PackedStringArray([
		"User-Agent: Order66-Game-Updater/%s" % get_local_version(),
	])
	var err := _http_download.request(download_url, headers, HTTPClient.METHOD_GET)
	if err != OK:
		_cleanup_staging()
		_fail("Could not start download (error %d)." % err)


func _on_api_request_completed(result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	var kind := _api_request_kind
	_api_request_kind = ""
	if kind == "manifest":
		if result == HTTPRequest.RESULT_SUCCESS and response_code >= 200 and response_code < 300:
			var m_parsed: Variant = JSON.parse_string(body.get_string_from_utf8())
			if typeof(m_parsed) == TYPE_DICTIONARY:
				var mdict: Dictionary = m_parsed
				if mdict.has("sha256") and not str(mdict["sha256"]).is_empty():
					_manifest_zip_sha256 = str(mdict["sha256"]).strip_edges().to_lower()
				if mdict.has("files") and typeof(mdict["files"]) == TYPE_ARRAY:
					_manifest_files = mdict["files"]
		if state == State.DOWNLOADING:
			_begin_zip_download()
		return

	if result != HTTPRequest.RESULT_SUCCESS:
		_fail("Network error while checking updates (code %d)." % result)
		check_finished.emit(false, latest_release)
		return
	if response_code == 404:
		latest_release = {}
		_set_state(State.UP_TO_DATE, "No published GitHub releases yet (local v%s)." % get_local_version())
		check_finished.emit(false, latest_release)
		return
	if response_code < 200 or response_code >= 300:
		_fail("GitHub API returned HTTP %d." % response_code)
		check_finished.emit(false, latest_release)
		return

	var parsed: Variant = JSON.parse_string(body.get_string_from_utf8())
	if typeof(parsed) != TYPE_DICTIONARY:
		_fail("Invalid response received from GitHub Releases.")
		check_finished.emit(false, latest_release)
		return

	latest_release = parse_github_release(parsed as Dictionary, get_local_version())
	if bool(latest_release.get("is_newer", false)):
		_set_state(State.UPDATE_AVAILABLE, "Update available: v%s (installed v%s)." % [str(latest_release["version"]), get_local_version()])
		check_finished.emit(true, latest_release)
	else:
		var remote_ver := str(latest_release.get("version", get_local_version()))
		if remote_ver.is_empty():
			remote_ver = get_local_version()
		_set_state(State.UP_TO_DATE, "Up to date (v%s)." % get_local_version())
		check_finished.emit(false, latest_release)


func _on_download_completed(result: int, response_code: int, _headers: PackedStringArray, _body: PackedByteArray) -> void:
	if state != State.DOWNLOADING:
		return
	if result != HTTPRequest.RESULT_SUCCESS or response_code < 200 or response_code >= 300:
		_cleanup_staging()
		_fail("Download failed (result=%d, HTTP %d)." % [result, response_code])
		return

	_set_state(State.VERIFYING, "Verifying SHA-256 checksum & extracting package...")
	var zip_path := _staged_zip_path
	var extract_dir := _staging_dir.path_join("extracted")
	var expected_sha := _manifest_zip_sha256
	var manifest_files := _manifest_files.duplicate(true)

	if _worker_thread != null and _worker_thread.is_started():
		_worker_thread.wait_to_finish()
	_worker_thread = Thread.new()
	var err := _worker_thread.start(func() -> void:
		var res := verify_and_extract_zip(zip_path, extract_dir, expected_sha, manifest_files, true)
		call_deferred("_on_extract_thread_done", res)
	)
	if err != OK:
		_worker_thread = null
		_cleanup_staging()
		_fail("Could not launch verification thread (error %d)." % err)


func _on_extract_thread_done(res: Dictionary) -> void:
	if _worker_thread != null and _worker_thread.is_started():
		_worker_thread.wait_to_finish()
	_worker_thread = null

	if not bool(res.get("ok", false)):
		_cleanup_staging()
		_fail(str(res.get("error", "Package verification failed.")))
		return

	if FileAccess.file_exists(_staged_zip_path):
		DirAccess.remove_absolute(_staged_zip_path)

	_set_state(State.APPLYING, "Applying update & restarting game...")
	var script_path := _staging_dir.path_join("apply_update.ps1")
	var f := FileAccess.open(script_path, FileAccess.WRITE)
	if f == null:
		_cleanup_staging()
		_fail("Could not write update helper script.")
		return
	f.store_string(build_apply_script_source())
	f.close()

	var inst_dir := get_install_dir().replace("/", "\\")
	var stage_win := _staging_dir.replace("/", "\\")
	var script_win := script_path.replace("/", "\\")
	var new_ver := str(latest_release.get("version", get_local_version()))
	var args := PackedStringArray([
		"-NoProfile",
		"-ExecutionPolicy", "Bypass",
		"-WindowStyle", "Hidden",
		"-File", script_win,
		"-ParentPid", str(OS.get_process_id()),
		"-InstallDir", inst_dir,
		"-StagingDir", stage_win,
		"-NewVersion", new_ver,
		"-ExeName", EXE_NAME,
	])
	var child_pid := OS.create_process("powershell.exe", args, false)
	if child_pid <= 0:
		_cleanup_staging()
		_fail("Could not launch Windows update helper process.")
		return

	_pending_quit_timer = 0.25


func _set_state(new_state: int, msg: String) -> void:
	state = new_state
	status_message = msg
	state_changed.emit(state, status_message)


func _fail(msg: String) -> void:
	_set_state(State.ERROR, msg)
	update_failed.emit(msg)


func _cleanup_staging() -> void:
	if not _staging_dir.is_empty():
		remove_dir_recursive(_staging_dir)


# ==============================================================================
# PURE STATIC HELPERS (UNIT-TESTED IN HEADLESS SUITE [13])
# ==============================================================================

static func normalize_version(raw: String) -> String:
	var s := raw.strip_edges()
	if s.begins_with("v") or s.begins_with("V"):
		s = s.substr(1)
	var dash_idx := s.find("-")
	if dash_idx >= 0:
		s = s.substr(0, dash_idx)
	var plus_idx := s.find("+")
	if plus_idx >= 0:
		s = s.substr(0, plus_idx)
	return s.strip_edges()


static func compare_versions(a: String, b: String) -> int:
	var na := normalize_version(a)
	var nb := normalize_version(b)
	var pa := na.split(".", false)
	var pb := nb.split(".", false)
	var count := maxi(pa.size(), pb.size())
	for i in count:
		var va := int(pa[i]) if i < pa.size() and pa[i].is_valid_int() else 0
		var vb := int(pb[i]) if i < pb.size() and pb[i].is_valid_int() else 0
		if va < vb:
			return -1
		if va > vb:
			return 1
	return 0


static func parse_github_release(payload: Dictionary, local_ver: String) -> Dictionary:
	var tag := str(payload.get("tag_name", "")).strip_edges()
	var ver := normalize_version(tag)
	var title := str(payload.get("name", tag)).strip_edges()
	var notes := str(payload.get("body", "")).strip_edges()
	var published_at := str(payload.get("published_at", "")).strip_edges()
	var html_url := str(payload.get("html_url", RELEASES_PAGE_URL)).strip_edges()

	var asset_name := ""
	var download_url := ""
	var asset_size := 0
	var asset_digest := ""
	var manifest_url := ""

	var assets_v: Variant = payload.get("assets", [])
	if typeof(assets_v) == TYPE_ARRAY:
		for raw_asset in assets_v:
			if typeof(raw_asset) != TYPE_DICTIONARY:
				continue
			var a: Dictionary = raw_asset
			var aname := str(a.get("name", "")).strip_edges()
			var aurl := str(a.get("browser_download_url", "")).strip_edges()
			if aname.to_lower() == "release_manifest.json" and not aurl.is_empty():
				manifest_url = aurl
			elif aname.to_lower().ends_with(".zip") and not aurl.is_empty() and download_url.is_empty():
				asset_name = aname
				download_url = aurl
				asset_size = int(a.get("size", 0))
				var raw_digest := str(a.get("digest", "")).strip_edges()
				if raw_digest.to_lower().begins_with("sha256:"):
					asset_digest = raw_digest.substr(7).to_lower()
				elif raw_digest.length() == 64:
					asset_digest = raw_digest.to_lower()

	var is_newer := (not ver.is_empty()) and (not download_url.is_empty()) and compare_versions(ver, local_ver) > 0
	return {
		"tag": tag,
		"version": ver,
		"title": title,
		"notes": notes,
		"published_at": published_at,
		"html_url": html_url,
		"asset_name": asset_name,
		"download_url": download_url,
		"asset_size": asset_size,
		"asset_digest": asset_digest,
		"manifest_url": manifest_url,
		"is_newer": is_newer,
	}


static func is_safe_zip_entry(entry_path: String) -> bool:
	var norm := entry_path.replace("\\", "/")
	if norm.is_empty():
		return false
	if norm.begins_with("/"):
		return false
	if norm.contains(":"):
		return false
	for seg in norm.split("/", false):
		if seg == "..":
			return false
	return true


static func verify_and_extract_zip(
	zip_path: String,
	extract_dir: String,
	expected_sha256: String = "",
	manifest_files: Array = [],
	require_game_binaries: bool = true
) -> Dictionary:
	if not FileAccess.file_exists(zip_path):
		return {"ok": false, "error": "Downloaded archive not found: %s" % zip_path}
	var zf := FileAccess.open(zip_path, FileAccess.READ)
	if zf == null:
		return {"ok": false, "error": "Cannot open downloaded archive for reading."}
	var zlen := zf.get_length()
	zf.close()
	if zlen <= 0:
		return {"ok": false, "error": "Downloaded archive is empty."}

	var actual_sha := FileAccess.get_sha256(zip_path).to_lower()
	if actual_sha.is_empty():
		return {"ok": false, "error": "Failed to compute archive SHA-256."}
	var exp_clean := expected_sha256.strip_edges().to_lower()
	if not exp_clean.is_empty() and actual_sha != exp_clean:
		return {"ok": false, "error": "Archive SHA-256 mismatch (expected %s, got %s)." % [exp_clean.left(12), actual_sha.left(12)]}

	remove_dir_recursive(extract_dir)
	var mk_err := DirAccess.make_dir_recursive_absolute(extract_dir)
	if mk_err != OK:
		return {"ok": false, "error": "Failed to create extraction directory (error %d)." % mk_err}

	var reader := ZIPReader.new()
	var open_err := reader.open(zip_path)
	if open_err != OK:
		return {"ok": false, "error": "Invalid or corrupted ZIP archive (error %d)." % open_err}

	var entries := reader.get_files()
	var extracted_files: Array[String] = []
	for raw_entry in entries:
		var entry := str(raw_entry)
		if not is_safe_zip_entry(entry):
			reader.close()
			return {"ok": false, "error": "Blocked unsafe ZIP entry path: %s" % entry}
		var norm := entry.replace("\\", "/")
		var dest_path := extract_dir.path_join(norm)
		if norm.ends_with("/"):
			DirAccess.make_dir_recursive_absolute(dest_path)
			continue
		var dir_err := DirAccess.make_dir_recursive_absolute(dest_path.get_base_dir())
		if dir_err != OK:
			reader.close()
			return {"ok": false, "error": "Failed to create folder for %s (error %d)." % [norm, dir_err]}
		var data := reader.read_file(entry)
		var out_f := FileAccess.open(dest_path, FileAccess.WRITE)
		if out_f == null:
			reader.close()
			return {"ok": false, "error": "Failed to write extracted file: %s" % norm}
		out_f.store_buffer(data)
		out_f.close()
		extracted_files.append(norm)
	reader.close()

	if require_game_binaries:
		for req_bin in [EXE_NAME, PCK_NAME]:
			var bp := extract_dir.path_join(req_bin)
			if not FileAccess.file_exists(bp):
				return {"ok": false, "error": "Missing required file in update package: %s" % req_bin}
			var bf := FileAccess.open(bp, FileAccess.READ)
			var blen := bf.get_length() if bf != null else 0
			if bf != null:
				bf.close()
			if blen <= 0:
				return {"ok": false, "error": "Required file in update package is empty: %s" % req_bin}

	if not manifest_files.is_empty():
		for item in manifest_files:
			if typeof(item) != TYPE_DICTIONARY:
				continue
			var entry_dict: Dictionary = item
			var fname := str(entry_dict.get("name", "")).replace("\\", "/")
			var fsha := str(entry_dict.get("sha256", "")).strip_edges().to_lower()
			if fname.is_empty() or not is_safe_zip_entry(fname):
				return {"ok": false, "error": "Invalid file entry in release manifest: %s" % fname}
			var fp := extract_dir.path_join(fname)
			if not FileAccess.file_exists(fp):
				return {"ok": false, "error": "Manifest file missing after extraction: %s" % fname}
			if not fsha.is_empty():
				var got_fsha := FileAccess.get_sha256(fp).to_lower()
				if got_fsha != fsha:
					return {"ok": false, "error": "Checksum mismatch for %s." % fname}

	return {
		"ok": true,
		"extracted_files": extracted_files,
		"sha256": actual_sha,
	}


static func consume_post_update_result(dir_path: String) -> Dictionary:
	var res_path := dir_path.path_join(RESULT_FILE_NAME)
	if not FileAccess.file_exists(res_path):
		return {}
	var f := FileAccess.open(res_path, FileAccess.READ)
	if f == null:
		return {}
	var txt := f.get_as_text()
	f.close()
	DirAccess.remove_absolute(res_path)
	var parsed: Variant = JSON.parse_string(txt)
	if typeof(parsed) == TYPE_DICTIONARY:
		return parsed as Dictionary
	return {}


static func remove_dir_recursive(abs_dir: String) -> void:
	var d := DirAccess.open(abs_dir)
	if d == null:
		return
	d.list_dir_begin()
	var item := d.get_next()
	while item != "":
		if item != "." and item != "..":
			var full := abs_dir.path_join(item)
			if d.current_is_dir():
				remove_dir_recursive(full)
			else:
				DirAccess.remove_absolute(full)
		item = d.get_next()
	d.list_dir_end()
	DirAccess.remove_absolute(abs_dir)


static func build_apply_script_source() -> String:
	return """param(
    [Parameter(Mandatory=$true)][int]$ParentPid,
    [Parameter(Mandatory=$true)][string]$InstallDir,
    [Parameter(Mandatory=$true)][string]$StagingDir,
    [Parameter(Mandatory=$true)][string]$NewVersion,
    [string]$ExeName = "Order66_Win64.exe",
    [switch]$SkipShortcuts,
    [switch]$SkipRelaunch
)

$ErrorActionPreference = 'Stop'
$logPath = Join-Path $InstallDir '_update.log'
$resultPath = Join-Path $InstallDir '_update_result.json'
$backupDir = Join-Path $InstallDir '_update_backup'
$extractedDir = Join-Path $StagingDir 'extracted'
$exePath = Join-Path $InstallDir $ExeName
$pckPath = Join-Path $InstallDir 'Order66_Win64.pck'

function Write-UpdateLog([string]$Message) {
    $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Add-Content -Path $logPath -Value "[$ts] $Message" -Encoding UTF8 -ErrorAction SilentlyContinue
}

function Write-ResultJson([string]$Status, [string]$ErrText = '') {
    $obj = @{
        status = $Status
        version = $NewVersion
        timestamp = (Get-Date -Format 'o')
        error = $ErrText
    }
    $json = $obj | ConvertTo-Json -Depth 3 -Compress
    [System.IO.File]::WriteAllText($resultPath, $json, (New-Object System.Text.UTF8Encoding($false)))
}

Write-UpdateLog "Starting update to v$NewVersion (ParentPid=$ParentPid)"

# 1. Wait up to 30 seconds for parent Godot process to exit
$waitDeadline = (Get-Date).AddSeconds(30)
while ((Get-Date) -lt $waitDeadline) {
    $proc = Get-Process -Id $ParentPid -ErrorAction SilentlyContinue
    if ($null -eq $proc) { break }
    Start-Sleep -Milliseconds 250
}

# 2. Wait up to 15 seconds for exclusive file unlock on exe & pck
$lockDeadline = (Get-Date).AddSeconds(15)
foreach ($target in @($exePath, $pckPath)) {
    if (-not (Test-Path $target)) { continue }
    while ((Get-Date) -lt $lockDeadline) {
        try {
            $fs = [System.IO.File]::Open($target, [System.IO.FileMode]::Open, [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
            $fs.Close()
            break
        } catch {
            Start-Sleep -Milliseconds 250
        }
    }
}

$backedUp = @()
$installed = @()

try {
    if (-not (Test-Path $extractedDir)) {
        throw "Extracted payload missing: $extractedDir"
    }
    if (Test-Path $backupDir) {
        Remove-Item -Path $backupDir -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

    $srcFiles = Get-ChildItem -Path $extractedDir -File -Recurse
    if ($srcFiles.Count -eq 0) {
        throw "No files found in extracted payload."
    }

    foreach ($sf in $srcFiles) {
        $rel = $sf.FullName.Substring($extractedDir.Length).TrimStart('\\', '/')
        $dest = Join-Path $InstallDir $rel
        $destDir = Split-Path -Path $dest -Parent
        if (-not (Test-Path $destDir)) {
            New-Item -ItemType Directory -Force -Path $destDir | Out-Null
        }
        if (Test-Path $dest) {
            $bak = Join-Path $backupDir $rel
            $bakDir = Split-Path -Path $bak -Parent
            if (-not (Test-Path $bakDir)) {
                New-Item -ItemType Directory -Force -Path $bakDir | Out-Null
            }
            Move-Item -Path $dest -Destination $bak -Force
            $backedUp += @{ dest = $dest; bak = $bak }
        }
        Move-Item -Path $sf.FullName -Destination $dest -Force
        $installed += $dest
        Write-UpdateLog "Swapped $rel"
    }

    if (-not $SkipShortcuts) {
        try {
            $desktop = [Environment]::GetFolderPath('Desktop')
            $startMenu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Order 66 - Fall of the Temple'
            New-Item -ItemType Directory -Force -Path $startMenu | Out-Null
            Get-ChildItem -Path $desktop -Filter 'Order 66*.lnk' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
            Get-ChildItem -Path $startMenu -Filter 'Order 66*.lnk' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
            $ws = New-Object -ComObject WScript.Shell
            $icoPath = Join-Path $InstallDir 'icon.ico'
            foreach ($lnk in @((Join-Path $desktop "Order 66 - Fall of the Temple (v$NewVersion).lnk"), (Join-Path $startMenu "Order 66 - Fall of the Temple (v$NewVersion).lnk"))) {
                $sc = $ws.CreateShortcut($lnk)
                $sc.TargetPath = $exePath
                $sc.WorkingDirectory = $InstallDir
                if (Test-Path $icoPath) {
                    $sc.IconLocation = "$icoPath,0"
                }
                $sc.Description = "Order 66: Fall of the Temple (v$NewVersion)"
                $sc.Save()
            }
            & ie4uinit.exe -show | Out-Null
            Write-UpdateLog "Updated shortcuts to v$NewVersion"
        } catch {
            Write-UpdateLog ("Shortcut refresh warning: " + $_.Exception.Message)
        }
    }

    Write-ResultJson -Status 'ok'
    if (Test-Path $backupDir) {
        Remove-Item -Path $backupDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    Write-UpdateLog "Update to v$NewVersion succeeded."
} catch {
    $errMsg = $_.Exception.Message
    Write-UpdateLog "Update failed, executing rollback: $errMsg"
    foreach ($p in $installed) {
        if (Test-Path $p) {
            Remove-Item -Path $p -Force -ErrorAction SilentlyContinue
        }
    }
    foreach ($entry in $backedUp) {
        if (Test-Path $entry.bak) {
            Move-Item -Path $entry.bak -Destination $entry.dest -Force -ErrorAction SilentlyContinue
        }
    }
    Write-ResultJson -Status 'rollback' -ErrText $errMsg
}

if (-not $SkipRelaunch -and (Test-Path $exePath)) {
    Start-Process -FilePath $exePath -WorkingDirectory $InstallDir
}
"""

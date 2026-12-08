import json, os, py_compile, shutil, stat, subprocess, sys
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

def on_rm_err(func, path, exc_info):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        pass

def run(cmd, cwd=None, check=True):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if check and p.returncode != 0:
        print(f'CMD_FAIL ({p.returncode}): {cmd}')
        print('STDOUT:', p.stdout[-1500:])
        print('STDERR:', p.stderr[-1500:])
        sys.exit(p.returncode)
    return p

V873 = Path(r'D:\Code\APAP-Private\v87-3')

# 1. Fix NavState.heading AttributeError in aa_runner.py
aa_p = V873 / 'src' / 'autopilot' / 'aa_runner.py'
aa_txt = aa_p.read_text(encoding='utf-8')
old_aa = '''                    if tgt_xy is not None and st.position is not None and st.heading is not None:
                        dx = float(tgt_xy[0]) - float(st.position[0])
                        dy = float(tgt_xy[1]) - float(st.position[1])
                        dist_m = math.hypot(dx, dy) / max(1e-6, float(self.units))
                        if dist_m >= 55.0:
                            desired_deg = math.degrees(math.atan2(dy, dx))
                            herr = abs(((desired_deg - float(st.heading) + 180.0) % 360.0) - 180.0)'''

new_aa = '''                    cur_hdg = st.character_yaw if getattr(st, 'character_yaw', None) is not None else getattr(st, 'camera_yaw', None)
                    if tgt_xy is not None and st.position is not None and cur_hdg is not None:
                        dx = float(tgt_xy[0]) - float(st.position[0])
                        dy = float(tgt_xy[1]) - float(st.position[1])
                        dist_m = math.hypot(dx, dy) / max(1e-6, float(self.units))
                        if dist_m >= 55.0:
                            desired_deg = math.degrees(math.atan2(dy, dx))
                            herr = abs(((desired_deg - float(cur_hdg) + 180.0) % 360.0) - 180.0)'''

assert old_aa in aa_txt, 'AA_HEADING_BLOCK NOT FOUND'
aa_txt = aa_txt.replace(old_aa, new_aa, 1)
aa_p.write_text(aa_txt, encoding='utf-8')
py_compile.compile(str(aa_p), doraise=True)
print('AA_HEADING_FIX_OK', flush=True)

# 2. Sync current v87-3 to public repo dev branch
def is_license_file(rel_posix: str) -> bool:
    low = rel_posix.lower()
    base = os.path.basename(low)
    if low.startswith('licenses/') or '/licenses/' in low:
        return True
    if base in ('license', 'license.md', 'license.txt', 'notice', 'notice.md', 'notice.txt', 'license_scope.md', 'copying', 'authors.md'):
        return True
    return False

def is_excluded_doc(rel_posix: str) -> bool:
    if is_license_file(rel_posix):
        return False
    low = rel_posix.lower()
    if low.startswith('docs/') or '/docs/' in low:
        return True
    if low.endswith('.md'):
        return True
    return False

tmp = Path(r'D:\Code\APAP-Private\_tmp_sync_pub_dev')
if tmp.exists():
    shutil.rmtree(tmp, onerror=on_rm_err)
tmp.mkdir(parents=True, exist_ok=True)
repo_dir = tmp / 'pub'

try:
    token = run(['gh', 'auth', 'token']).stdout.strip()
    user_json = json.loads(run(['gh', 'api', 'user']).stdout)
    gh_login = user_json.get('login', 'xeKapw')
    gh_id = user_json.get('id', '')
    gh_email = user_json.get('email') or (f'{gh_id}+{gh_login}@users.noreply.github.com' if gh_id else f'{gh_login}@users.noreply.github.com')

    remote_url = f'https://x-access-token:{token}@github.com/xeKapw/AzurPromilia-AutoPilot.git'
    run(['git', 'clone', '--depth', '5', '--branch', 'dev', remote_url, str(repo_dir)])
    run(['git', 'config', 'user.name', gh_login], cwd=repo_dir)
    run(['git', 'config', 'user.email', gh_email], cwd=repo_dir)

    for item in list(repo_dir.iterdir()):
        if item.name == '.git':
            continue
        if item.is_dir():
            shutil.rmtree(item, onerror=on_rm_err)
        else:
            item.unlink()

    EXCLUDE_EXTS = {'.apnav', '.prev', '.old', '.pyc', '.pyo'}
    copied = 0
    for dirpath, dirnames, filenames in os.walk(V873):
        rel_dir = Path(dirpath).relative_to(V873)
        pruned = []
        for d in dirnames:
            if d in {'.git', '__pycache__', 'node_modules', '_tmp', '.pytest_cache', 'special_kibo_outputs', 'logs', 'docs'}:
                continue
            if d in {'bin', 'obj'} and len(rel_dir.parts) >= 1 and rel_dir.parts[0] == 'native':
                continue
            pruned.append(d)
        dirnames[:] = pruned

        for fn in filenames:
            rel_posix = (rel_dir / fn).as_posix() if str(rel_dir) != '.' else fn
            low = fn.lower()
            if any(low.endswith(ext) for ext in EXCLUDE_EXTS):
                continue
            if 'nav_exp' in rel_dir.parts and (low.startswith('nav_mesh_') or low.startswith('colliders_')):
                continue
            if is_excluded_doc(rel_posix):
                continue
            dst_dir = repo_dir / rel_dir
            dst_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(os.path.join(dirpath, fn), dst_dir / fn)
            copied += 1

    run(['git', 'add', '-A'], cwd=repo_dir)
    st = run(['git', 'status', '--short'], cwd=repo_dir).stdout.strip()
    print(f'COPIED={copied}, CHANGED_FILES={len(st.splitlines())}', flush=True)
    if st:
        run([
            'git', 'commit', '-m',
            'fix: 修复刷怪贴环与陆行控制、高DPI边框及直线冲刺朝向异常'
        ], cwd=repo_dir)
        run(['git', 'push', 'origin', 'dev'], cwd=repo_dir)
    sha = run(['git', 'rev-parse', '--short', 'HEAD'], cwd=repo_dir).stdout.strip()
    print(f'SYNC_PUB_DEV_OK sha={sha}', flush=True)
finally:
    shutil.rmtree(tmp, onerror=on_rm_err)
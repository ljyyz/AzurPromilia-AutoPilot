import json, os, shutil, stat, subprocess, sys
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

V873 = Path(r'D:\Code\APAP-Private\v87-3')
tmp = Path(r'D:\Code\APAP-Private\_tmp_pub_dev')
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
    run(['git', 'clone', '--depth', '5', '--no-single-branch', remote_url, str(repo_dir)])
    run(['git', 'config', 'user.name', gh_login], cwd=repo_dir)
    run(['git', 'config', 'user.email', gh_email], cwd=repo_dir)

    r_br = run(['git', 'branch', '-r'], cwd=repo_dir).stdout
    if 'origin/dev' in r_br:
        run(['git', 'checkout', '-B', 'dev', 'origin/dev'], cwd=repo_dir)
    else:
        run(['git', 'checkout', '-B', 'dev', 'origin/main'], cwd=repo_dir)

    for item in list(repo_dir.iterdir()):
        if item.name == '.git':
            continue
        if item.is_dir():
            shutil.rmtree(item, onerror=on_rm_err)
        else:
            item.unlink()

    EXCLUDE_EXTS = {'.apnav', '.prev', '.old', '.pyc', '.pyo'}
    copied = 0
    skipped_docs = []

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
                skipped_docs.append(rel_posix)
                continue
            dst_dir = repo_dir / rel_dir
            dst_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(os.path.join(dirpath, fn), dst_dir / fn)
            copied += 1

    print(f'COPIED={copied}, SKIPPED_DOCS={len(skipped_docs)} -> {sorted(skipped_docs)}', flush=True)

    # Strict audit on staged tree
    bad = []
    for p in repo_dir.rglob('*'):
        if '.git' in p.parts or not p.is_file():
            continue
        rel_posix = p.relative_to(repo_dir).as_posix()
        low = p.name.lower()
        if low.endswith('.apnav') or low.startswith('colliders_') or low.startswith('nav_mesh_') or is_excluded_doc(rel_posix):
            bad.append(rel_posix)
    assert not bad, f'Blocked files leaked: {bad}'

    run(['git', 'add', '-A'], cwd=repo_dir)
    st = run(['git', 'status', '--short'], cwd=repo_dir).stdout.strip()
    print('GIT_STATUS_LINES=', len(st.splitlines()), flush=True)
    if st:
        run([
            'git', 'commit', '-m',
            'feat: 初始化插件化底座与基础地形 dev 分支（剥离网格包与旧文档）'
        ], cwd=repo_dir)
    sha = run(['git', 'rev-parse', '--short', 'HEAD'], cwd=repo_dir).stdout.strip()
    run(['git', 'push', '-u', 'origin', 'dev'], cwd=repo_dir)
    print(f'PUSH_PUBLIC_DEV_OK sha={sha}', flush=True)
finally:
    shutil.rmtree(tmp, onerror=on_rm_err)
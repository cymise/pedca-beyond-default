"""결정 20: 고정 후보 다섯 개를 독립 seed 4–8에서 검증한다."""
from __future__ import annotations
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import socket
import subprocess
import shutil
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from experiments import density_crosscheck as dc
from experiments import density_judgment as dj
from experiments import oracle_grid as og
from pedca_sim.harness.report import mean_ci95

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PLAN = ROOT / 'experiments/plans/density_seed48/plan.json'
DEFAULT_OUT = ROOT / 'experiments/results/density_seed48'
SEEDS = (4, 5, 6, 7, 8)
LABELS = (og.DEFAULT_COMBO.label, 'a2_cw7-7_ds0_p4_q1', 'a2_cw3-7_ds0_p4_q1',
          'a1_cw3-7_ds0_p4_q1', 'a2_cw1-3_ds0_p4_q1')
# 후보−기준 방향. CW 1/3 분기는 M6에서 출발한다(결정 20).
PAIRS = ((LABELS[1], LABELS[0]), (LABELS[2], LABELS[1]),
         (LABELS[3], LABELS[2]), (LABELS[4], LABELS[2]),
         *((label, LABELS[0]) for label in LABELS[2:]))
METRIC = 'worst_vo_p95_us'


def cells():
    return [dict(cell_id=f'n{n}_vo{v}_msdu{m}', num_sta=n, num_vo=v, vo_msdu_bytes=m)
            for n, v, m in (*dc.NEW_CELLS, *dc.REUSE_CELLS)]


def normalize_cell_ids(cell_ids=None):
    available = [cell['cell_id'] for cell in cells()]
    if cell_ids is None:
        return available
    if isinstance(cell_ids, str):
        cell_ids = [item.strip() for item in cell_ids.split(',')]
    requested = list(cell_ids)
    if not requested or any(not isinstance(item, str) or not item for item in requested):
        raise ValueError('--cells에는 하나 이상의 셀 ID가 필요하다')
    if len(requested) != len(set(requested)):
        raise ValueError('--cells에 중복 셀 ID가 있다')
    unknown = sorted(set(requested)-set(available))
    if unknown:
        raise ValueError(f'계획에 없는 셀 ID: {unknown}')
    chosen = set(requested)
    return [cell_id for cell_id in available if cell_id in chosen]


def validate_manifest_name(name):
    if (not isinstance(name, str) or not name.endswith('.json') or
        Path(name).name != name or '/' in name or '\\' in name or name in {'.json', '..json'}):
        raise ValueError('manifest 이름은 경로 없는 .json 파일명이어야 한다')
    return name


def make_plan():
    """호스트·결과 경로와 독립된 사전 고정 연구 설계다."""
    return dict(format=1, decision='DECISIONS.md 결정 20 (2026-10-29)',
        original_execution_source='bcb944d', candidate_labels=list(LABELS),
        seeds=list(SEEDS), episode_us=5_000_000, bandwidth_mhz=80,
        cells=cells(), run_count=375,
        comparisons=[dict(candidate=a, reference=b) for a, b in PAIRS], metric=METRIC,
        confidence=dict(method='paired seed Student-t CI95', n=5, t=2.776),
        multiplicity=dict(nominal_pair_cell_comparisons=105, adjustment='없음; 비교쌍 7개 × 셀 15개, 개별 CI95'),
        selection='독립 seed에서 재선택 금지; 사전 고정 비교쌍별 증거만 보고',
        criteria=dict(
            k1_i='후보−사전고정 기준 paired CI95 하한 > 0 및 기준 대비 평균 손해 >= 10%',
            k1_ii='기본값 대비 이득 <= 0 및 후보−기본값 paired CI95 하한 > 0',
            k1_iii='기본값 대비 BE TXOP 합계 평균 감소 >= 10% 또는 후보 VO 폐기 발생',
            be_warning='STA/AP 평균 감소 >= 10%는 별도 경고; BE 없는 셀은 비용 미정',
            k2='K1 미충족 및 (비교쌍 CI95가 0 포함 또는 상대 손해 < 10%); 동등성 입증 아님',
            k3='paired CI95 폭 > |paired 평균|; K2와 함께 보고'))


def load_plan(path):
    plan = json.loads(Path(path).read_text(encoding='utf-8'))
    if plan != make_plan():
        raise ValueError('plan.json이 결정 20의 사전 고정 설계와 다르다')
    return plan


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def row_sha256(row):
    payload = json.dumps({key: row[key] for key in og.RUN_COLUMNS}, sort_keys=True,
        separators=(',', ':'), ensure_ascii=False, allow_nan=True).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def row_checkpoint_key(row):
    return f"{row['combo']}|{row['seed']}"


def validate_row_checkpoints(record, rows, path):
    checkpoints = record.get('row_checkpoints')
    if not isinstance(checkpoints, dict):
        raise ValueError(f'{path}: row checkpoint 기록 누락')
    actual = {row_checkpoint_key(row): row_sha256(row) for row in rows}
    if checkpoints != actual:
        raise ValueError(f'{path}: 행 checkpoint 불일치(고아 행/변조/누락); 수동 검토 전 재개하지 않는다')


def validate_execution_commit(execution_sha, plan_path, sources):
    """manifest SHA가 계획·모든 실행 소스의 실제 git tree와 일치해야 한다."""
    if not re.fullmatch(r'[0-9a-f]{40}', str(execution_sha)):
        raise ValueError('manifest 실행 git SHA 형식 불일치')
    paths = dict(sources)
    plan_path = Path(plan_path).resolve()
    paths[plan_path.relative_to(ROOT).as_posix()] = sha256(plan_path)
    for name, digest in paths.items():
        try:
            committed = git('show', f'{execution_sha}:{name}')
        except subprocess.CalledProcessError as exc:
            raise ValueError(f'manifest 실행 git SHA에서 경로를 읽을 수 없다: {name}') from exc
        if hashlib.sha256(committed).hexdigest() != digest:
            raise ValueError(f'manifest 실행 git SHA의 계획/소스와 기록 SHA가 다르다: {name}')


def write_json(path, value):
    """같은 디렉터리 안의 임시 파일을 원자적으로 교체한다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)+'\n', encoding='utf-8')
    os.replace(temp, path)


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True).stdout


def committed_plan(path):
    """계획 바이트가 HEAD에 커밋되어 있어야 실제 실행할 수 있다."""
    path = Path(path).resolve()
    relative = path.relative_to(ROOT).as_posix()
    if git('show', f'HEAD:{relative}') != path.read_bytes():
        raise ValueError('plan.json을 실행 전에 커밋해야 한다')
    return git('rev-parse', 'HEAD').decode().strip()


def source_hashes():
    """실제 실행 소스는 원 실험 bcb944d와 구별하여 manifest에 고정한다."""
    paths = sorted((ROOT/'pedca_sim').rglob('*.py'))
    paths += [ROOT/'experiments'/name for name in
              ('oracle_grid.py', 'density_judgment.py', 'density_crosscheck.py', 'density_seed48.py')]
    return {p.relative_to(ROOT).as_posix(): sha256(p) for p in paths}


def committed_sources(sources):
    """실행 SHA가 가리키는 커밋과 실제 소스 바이트가 일치해야 한다."""
    for name, digest in sources.items():
        if hashlib.sha256(git('show', f'HEAD:{name}')).hexdigest() != digest:
            raise ValueError(f'실행 소스가 HEAD와 다르다: {name}; 먼저 커밋해야 한다')


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def execution_spec(cell, out, workers):
    """실제 직접 실행 함수와 고정 Task 인자를 기록한다(CLI 명령을 가장하지 않는다)."""
    return dict(function='experiments.oracle_grid.execute', task_builder='experiments.oracle_grid.plan_tasks',
        grid='coarse', combo_labels=list(LABELS), num_sta=cell['num_sta'], num_vo=cell['num_vo'],
        seeds=list(SEEDS), episode_us=5_000_000, vo_msdu_bytes=cell['vo_msdu_bytes'],
        bandwidth_mhz=80, workers=workers, runs_csv=str(Path(out)/'runs.csv'))


def read_rows(path, cell, *, complete):
    """손상·중복·설정 혼합을 버리지 않고 거부한다. 재개 시 부분 집합만 허용한다."""
    path = Path(path)
    with path.open(newline='', encoding='utf-8') as handle:
        if csv.DictReader(handle).fieldnames != list(og.RUN_COLUMNS):
            raise ValueError(f'{path}: CSV 헤더 불일치')
    rows, bad = og.load_runs(path)
    if bad:
        raise ValueError(f'{path}: 손상 행 {bad}개')
    expected_keys = {(a, s) for a in LABELS for s in SEEDS}
    keys = [(r['combo'], r['seed']) for r in rows]
    if len(keys) != len(set(keys)) or not set(keys) <= expected_keys:
        raise ValueError(f'{path}: 중복 또는 계획 밖 행')
    for r in rows:
        expected = (cell['num_sta'], cell['num_vo'], cell['num_vo'], 5_000_000, cell['vo_msdu_bytes'], 80)
        actual = tuple(r[k] for k in ('num_sta','num_vo','cfg_num_pedca','episode_us','vo_msdu_bytes','bandwidth_mhz'))
        combo = og.Combo(**{k:r[k] for k in og.PARAM_COLUMNS})
        if (actual != expected or combo.label != r['combo'] or r['cfg_sta_view'] != combo.label
            or r['cfg_pedca_aifsn'] != combo.aifsn or r['cfg_ap_edca_cwmax_be'] != 63
            or r['grid'] != 'coarse' or r['is_default'] != (combo == og.DEFAULT_COMBO)):
            raise ValueError(f'{path}: 설정/파라미터 되읽기 불일치')
        dj.validate_kpi_values(r, str(path))
        if r[METRIC] <= 0 or not math.isfinite(r['wall_s']) or r['wall_s'] < 0:
            raise ValueError(f'{path}: {METRIC} 양수 조건 또는 wall_s 불일치')
        count_keys = ('be_txops', 'be_txops_sta', 'be_txops_ap', 'drops_retry',
            'drops_lifetime', 'vo_drops_retry', 'vo_drops_lifetime')
        if any(r[key] < 0 for key in count_keys):
            raise ValueError(f'{path}: BE/VO TXOP 또는 폐기 count KPI가 음수다')
        if not math.isclose(r['be_txops'], r['be_txops_sta'] + r['be_txops_ap'],
                rel_tol=0.0, abs_tol=1e-9):
            raise ValueError(f'{path}: BE TXOP 합계와 STA/AP 합계가 다르다')
        if len(r['fingerprint']) != 64 or any(c not in '0123456789abcdef' for c in r['fingerprint']):
            raise ValueError(f'{path}: fingerprint 형식 불일치')
    if complete and set(keys) != expected_keys:
        raise ValueError(f'{path}: 후보×seed 누락 {len(expected_keys-set(keys))}행')
    return rows


def check_sources(expected):
    if source_hashes() != expected:
        raise ValueError('실행 소스가 최초 manifest와 다르다; 섞어서 재개하지 않는다')


def validate_manifest(manifest, plan_path, sources, *, selected_cells=None):
    if (manifest.get('format') != 2 or manifest.get('plan_sha256') != sha256(plan_path)
        or manifest.get('source_sha256') != sources or manifest.get('original_execution_source') != 'bcb944d'):
        raise ValueError('manifest의 계획·실행 소스·원 실험 계보 불일치')
    if (not isinstance(manifest.get('execution_git_sha'), str) or
        not re.fullmatch(r'[0-9a-f]{40}', manifest['execution_git_sha']) or
        not isinstance(sources, dict) or not sources or
        any(not isinstance(v, str) or not re.fullmatch(r'[0-9a-f]{64}', v) for v in sources.values())):
        raise ValueError('manifest 실행 git SHA/소스 SHA 형식 불일치')
    validate_execution_commit(manifest['execution_git_sha'], plan_path, sources)
    records = manifest.get('cells')
    selected = manifest.get('selected_cells')
    if (not isinstance(selected, list) or selected != normalize_cell_ids(selected) or
        not isinstance(records, dict) or not set(records) <= set(selected)):
        raise ValueError('manifest 셀 목록/선택 범위 불일치')
    if selected_cells is not None and selected != normalize_cell_ids(selected_cells):
        raise ValueError('기존 manifest와 요청 --cells 범위가 다르다')


def validate_completed(record, path):
    """완료 판정은 rc0·25행·정상 SHA를 모두 요구한다."""
    if (record.get('status') != 'completed' or record.get('returncode') != 0 or
        record.get('rows') != 25 or not isinstance(record.get('csv_sha256'), str) or
        not re.fullmatch(r'[0-9a-f]{64}', record['csv_sha256']) or
        not Path(path).is_file() or record['csv_sha256'] != sha256(path)):
        raise ValueError('완료 기록의 returncode/행 수/CSV SHA 불일치')


def run_plan(plan_path, out, workers, *, resume=False, dry_run=False, cell_ids=None,
             manifest_name='run_manifest.json'):
    plan_path, out = Path(plan_path).resolve(), Path(out).resolve()
    load_plan(plan_path)
    selected = normalize_cell_ids(cell_ids)
    manifest_name = validate_manifest_name(manifest_name)
    selected_cells = [cell for cell in cells() if cell['cell_id'] in selected]
    if workers < 1:
        raise ValueError('workers는 양의 정수여야 한다')
    if dry_run:
        print(json.dumps(dict(run_count=len(selected_cells)*25, cells=len(selected_cells),
            selected_cells=selected, comparisons=7, workers=workers,
            executions=[execution_spec(c, out/c['cell_id'], workers) for c in selected_cells]), ensure_ascii=False, indent=2))
        return
    execution_sha = committed_plan(plan_path)
    out.mkdir(parents=True, exist_ok=True)
    lock = out/f'.{manifest_name}.lock'
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise ValueError(f'동시 실행 잠금 존재: {lock}; 실행 중인 프로세스를 확인해야 한다') from exc
    try:
        os.write(fd, f'{socket.gethostname()} {os.getpid()}\n'.encode())
        os.close(fd)
        manifest_path = out/manifest_name
        sources = source_hashes()
        committed_sources(sources)
        if manifest_path.exists():
            if not resume:
                raise ValueError('기존 결과는 --resume으로만 재개한다')
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            validate_manifest(manifest, plan_path, sources, selected_cells=selected)
        else:
            if any((out/c['cell_id']/'runs.csv').exists() for c in selected_cells):
                raise ValueError('manifest 없는 CSV를 새 실행으로 인정하지 않는다')
            validate_execution_commit(execution_sha, plan_path, sources)
            manifest = dict(format=2, plan_sha256=sha256(plan_path), source_sha256=sources,
                original_execution_source='bcb944d', execution_git_sha=execution_sha,
                started_utc=now(), host=socket.gethostname(), hosts=[socket.gethostname()],
                selected_cells=selected, platform=platform.platform(), python=sys.version, cells={})
            write_json(manifest_path, manifest)
        # 손상된 뒤 셀이 발견되기 전에 앞 셀을 실행하지 않도록 전체 결과를 먼저 검사한다.
        for cell in selected_cells:
            cell_id = cell['cell_id']
            path = out/cell_id/'runs.csv'
            record = manifest['cells'].get(cell_id)
            if path.exists():
                if record is None:
                    raise ValueError(f'{cell_id}: 시도 기록 없는 CSV')
                rows = read_rows(path, cell, complete=record.get('status') == 'completed')
                validate_row_checkpoints(record, rows, path)
                if record.get('status') == 'completed':
                    validate_completed(record, path)
            elif record is not None and (record.get('status') == 'completed' or record.get('row_checkpoints')):
                raise ValueError(f'{cell_id}: 기록된 행 checkpoint가 있는데 CSV가 누락됐다')
        for cell in selected_cells:
            check_sources(sources)
            cell_id = cell['cell_id']
            path = out/cell_id/'runs.csv'
            record = manifest['cells'].get(cell_id)
            if path.exists():
                if record is None:
                    raise ValueError(f'{cell_id}: 시도 기록 없는 CSV')
                existing_rows = read_rows(path, cell, complete=record.get('status') == 'completed')
                validate_row_checkpoints(record, existing_rows, path)
                if record.get('status') == 'completed':
                    validate_completed(record, path)
                    if record.get('csv_sha256') != sha256(path):
                        raise ValueError(f'{cell_id}: 완료 CSV SHA 불일치')
                    continue
            elif record is not None and (record.get('status') == 'completed' or record.get('row_checkpoints')):
                raise ValueError(f'{cell_id}: 기록된 행 checkpoint가 있는데 CSV가 누락됐다')
            path.parent.mkdir(parents=True, exist_ok=True)
            execution = execution_spec(cell, path.parent, workers)
            history = [] if record is None else [*record.get('attempts', []),
                {k:v for k,v in record.items() if k != 'attempts'}]
            row_checkpoints = {} if record is None else dict(record.get('row_checkpoints', {}))
            record = dict(status='running', started_utc=now(), execution=execution,
                row_checkpoints=row_checkpoints, attempts=history)
            manifest['cells'][cell_id] = record
            write_json(manifest_path, manifest)
            path.parent.mkdir(parents=True, exist_ok=True)
            existing = read_rows(path, cell, complete=False) if path.exists() else []
            validate_row_checkpoints(record, existing, path) if path.exists() else None
            done = {(row['combo'], row['num_sta'], row['seed']) for row in existing}
            combo_by_label = {combo.label: combo for combo in og.coarse_grid()}
            combos = [combo_by_label[label] for label in LABELS]
            tasks = og.plan_tasks(combos, [cell['num_sta']], SEEDS, episode_us=5_000_000,
                vo_msdu_bytes=cell['vo_msdu_bytes'], grid='coarse', done=done,
                bandwidth_mhz=80, num_vo=cell['num_vo'])
            cell_locks = out/'.cell_locks'
            cell_locks.mkdir(exist_ok=True)
            cell_lock = cell_locks/f'{cell_id}.lock'
            try:
                cell_fd = os.open(cell_lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError as exc:
                raise ValueError(f'{cell_id}: 다른 manifest가 이미 실행 중이다') from exc
            os.write(cell_fd, f'{socket.gethostname()} {os.getpid()}\n'.encode())
            os.close(cell_fd)
            started = time.perf_counter()
            print(f'{now()} 시작 {cell_id}: 남은 {len(tasks)}개 직접 실행', flush=True)
            try:
                # 잠금 대기 사이 다른 실행이 행을 썼다면 오래된 done 집합으로 재실행하지 않는다.
                locked_rows = read_rows(path, cell, complete=False) if path.exists() else []
                validate_row_checkpoints(record, locked_rows, path)
                busy = dc.menu_processes()
                if busy:
                    raise RuntimeError('메뉴 학습/평가 프로세스 실행 중: '+'; '.join(busy))
                def persist_row(task, row):
                    og.append_run(path, row)
                    record['row_checkpoints'][row_checkpoint_key(row)] = row_sha256(row)
                    write_json(manifest_path, manifest)
                og.execute(tasks, workers, persist_row)
                record.update(finished_utc=now(), wall_s=time.perf_counter()-started, returncode=0)
                check_sources(sources)
                rows = read_rows(path, cell, complete=True)
                record.update(status='completed', csv_sha256=sha256(path), rows=len(rows))
                write_json(manifest_path, manifest)
                print(f'{now()} 완료 {cell_id}: {len(rows)}행', flush=True)
            except BaseException:
                record.update(finished_utc=now(), wall_s=time.perf_counter()-started, status='failed')
                write_json(manifest_path, manifest)
                raise
            finally:
                cell_lock.unlink(missing_ok=True)
        manifest['completed_utc'] = now()
        write_json(manifest_path, manifest)
    finally:
        lock.unlink(missing_ok=True)



def resolve_source_manifest(value):
    path = Path(value).resolve()
    if path.is_dir():
        matches = sorted(path.glob('run_manifest*.json'))
        if len(matches) != 1:
            raise ValueError(f'{path}: source 디렉터리에서 manifest 하나를 특정할 수 없다')
        path = matches[0]
    if not path.is_file():
        raise ValueError(f'source manifest가 없다: {path}')
    return path


def merge_manifests(plan_path, out, manifest_paths):
    """분할 실행 manifest와 셀 CSV를 검증하고 전체 15셀 receipt를 만든다."""
    plan_path, out = Path(plan_path).resolve(), Path(out).resolve()
    load_plan(plan_path)
    if len(manifest_paths) < 2:
        raise ValueError('두 개 이상의 source manifest가 필요하다')
    paths = [resolve_source_manifest(path) for path in manifest_paths]
    if len(set(paths)) != len(paths):
        raise ValueError('source manifest 경로가 중복됐다')
    sources = source_hashes()
    expected_plan_sha = sha256(plan_path)
    expected_ids = normalize_cell_ids()
    merged_cells = {}
    receipts = []
    hosts = []
    first = None
    staged = []
    for manifest_path in paths:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        validate_manifest(manifest, plan_path, sources)
        if manifest['plan_sha256'] != expected_plan_sha:
            raise ValueError(f'{manifest_path}: plan SHA 불일치')
        if first is None:
            first = manifest
        elif (manifest['execution_git_sha'] != first['execution_git_sha'] or
              manifest['source_sha256'] != first['source_sha256'] or
              manifest['plan_sha256'] != first['plan_sha256'] or
              manifest['original_execution_source'] != first['original_execution_source']):
            raise ValueError('분할 manifest 간 실행 commit/source/plan 계보가 다르다')
        selected = manifest['selected_cells']
        if set(manifest['cells']) != set(selected):
            raise ValueError(f'{manifest_path}: 선택한 셀 전부의 기록이 없다')
        overlap = set(merged_cells) & set(selected)
        if overlap:
            raise ValueError(f'분할 셀 범위 중복: {sorted(overlap)}')
        host_list = manifest.get('hosts') or [manifest.get('host', 'unknown')]
        for host in host_list:
            if host not in hosts:
                hosts.append(host)
        receipts.append(dict(path=str(manifest_path), sha256=sha256(manifest_path),
            host=manifest.get('host', 'unknown'), hosts=host_list,
            selected_cells=selected))
        for cell_id in selected:
            cell = next(item for item in cells() if item['cell_id'] == cell_id)
            record = manifest['cells'][cell_id]
            source_csv = Path(record.get('execution', {}).get('runs_csv', ''))
            if not source_csv.is_file():
                source_csv = manifest_path.parent/cell_id/'runs.csv'
            validate_completed(record, source_csv)
            rows = read_rows(source_csv, cell, complete=True)
            validate_row_checkpoints(record, rows, source_csv)
            dest_csv = out/cell_id/'runs.csv'
            if dest_csv.exists() and sha256(dest_csv) != record['csv_sha256']:
                raise ValueError(f'{dest_csv}: 기존 CSV가 source receipt와 다르다')
            merged_record = json.loads(json.dumps(record))
            merged_record['receipt_manifest_sha256'] = receipts[-1]['sha256']
            merged_record['receipt_host'] = manifest.get('host', 'unknown')
            merged_record['execution']['origin_runs_csv'] = str(source_csv)
            merged_record['execution']['runs_csv'] = str(dest_csv)
            merged_cells[cell_id] = merged_record
            staged.append((source_csv, dest_csv, record['csv_sha256']))
    missing = set(expected_ids)-set(merged_cells)
    if missing:
        raise ValueError(f'분할 결과에 셀이 빠졌다: {sorted(missing)}')
    if set(merged_cells) != set(expected_ids):
        raise ValueError('병합 셀이 계획된 15셀과 다르다')
    out.mkdir(parents=True, exist_ok=True)
    final_manifest = out/'run_manifest.json'
    if final_manifest.exists():
        raise FileExistsError(f'{final_manifest}가 이미 있다; 덮어쓰지 않는다')
    for source_csv, dest_csv, digest in staged:
        dest_csv.parent.mkdir(parents=True, exist_ok=True)
        if dest_csv.exists():
            continue
        shutil.copyfile(source_csv, dest_csv)
        if sha256(dest_csv) != digest:
            raise ValueError(f'복사 후 CSV SHA 불일치: {dest_csv}')
    combined = dict(format=2, plan_sha256=expected_plan_sha,
        source_sha256=first['source_sha256'], original_execution_source=first['original_execution_source'],
        execution_git_sha=first['execution_git_sha'], host='distributed', hosts=hosts,
        selected_cells=expected_ids, started_utc=min(m['started_utc'] for m in
            (json.loads(path.read_text(encoding='utf-8')) for path in paths)),
        completed_utc=now(), platform='distributed', python=sys.version,
        merge_receipts=receipts, cells=merged_cells)
    write_json(final_manifest, combined)
    validate_manifest(combined, plan_path, sources)
    print(f'병합 완료: {final_manifest} ({len(merged_cells)}셀, {len(hosts)}호스트)')
    return combined

def pct(candidate, reference):
    a, b = sum(candidate)/len(candidate), sum(reference)/len(reference)
    return (a-b)/b*100 if b else None


def analyze_cell(rows, cell):
    """최선을 고르지 않고 미리 정한 일곱 비교쌍을 seed로 조인한다."""
    by = {a:{r['seed']:r for r in rows if r['combo'] == a} for a in LABELS}
    records = []
    for candidate, reference in PAIRS:
        get = lambda a,m: [by[a][s][m] for s in SEEDS]
        delta = mean_ci95([a-b for a,b in zip(get(candidate,METRIC), get(reference,METRIC))])
        base_delta = mean_ci95([a-b for a,b in zip(get(candidate,METRIC), get(LABELS[0],METRIC))])
        relative = pct(get(candidate,METRIC), get(reference,METRIC))
        base_change = pct(get(candidate,METRIC), get(LABELS[0],METRIC))
        k1_i = delta['ci95_low'] > 0 and relative is not None and relative >= 10
        k1_ii = base_change is not None and base_change >= 0 and base_delta['ci95_low'] > 0
        metrics = ('be_txops', 'be_txops_sta', 'be_txops_ap')
        changes = {m:pct(get(candidate,m),get(LABELS[0],m)) for m in metrics}
        drops = sum(by[candidate][s]['vo_drops_retry']+by[candidate][s]['vo_drops_lifetime'] for s in SEEDS)
        k1_be = changes['be_txops'] is not None and changes['be_txops'] <= -10
        k1 = k1_i or k1_ii or k1_be or drops > 0
        latency = delta['ci95_low'] <= 0 <= delta['ci95_high'] or (relative is not None and relative < 10)
        r = dict(**cell, candidate=candidate, reference=reference, seed_n=5,
            relative_reference_pct=relative, default_gain_pct=None if base_change is None else -base_change,
            k1_i_pair=k1_i, k1_ii_default=k1_ii,
            k1_be_total=k1_be if changes['be_txops'] is not None else None,
            vo_drops_total=drops, k1_vo_drop=drops > 0,
            k2_pair_latency_no_k1=(not k1 and latency), be_cost_defined=changes['be_txops'] is not None,
            k3_wide_ci=delta['ci95_high']-delta['ci95_low'] > abs(delta['mean']))
        for prefix, stats in (('p95_us',mean_ci95(get(candidate,METRIC))),
                ('p99_us',mean_ci95(get(candidate,'worst_vo_p99_us'))),
                ('reference_p95_us',mean_ci95(get(reference,METRIC))),
                ('delta_reference_us',delta), ('delta_default_us',base_delta)):
            r.update({f'{prefix}_{k}':v for k,v in stats.items()})
        for m in metrics:
            stats = mean_ci95([a-b for a,b in zip(get(candidate,m),get(LABELS[0],m))])
            r.update({f'{m}_delta_{k}':v for k,v in stats.items()})
            r[f'{m}_change_pct'] = changes[m]
            r[f'{m}_warning_ge10pct'] = changes[m] <= -10 if changes[m] is not None else None
        records.append(r)
    return records


def summarize(plan_path, out):
    plan_path, out = Path(plan_path).resolve(), Path(out).resolve()
    load_plan(plan_path)
    manifest = json.loads((out/'run_manifest.json').read_text(encoding='utf-8'))
    validate_manifest(manifest, plan_path, source_hashes())
    all_selected = normalize_cell_ids()
    if manifest['selected_cells'] != all_selected or set(manifest['cells']) != set(all_selected):
        raise ValueError('요약에는 15셀 전체를 포함한 병합 manifest가 필요하다')
    records = []
    for cell in cells():
        path = out/cell['cell_id']/'runs.csv'
        r = manifest['cells'].get(cell['cell_id'], {})
        validate_completed(r, path)
        records.extend(analyze_cell(read_rows(path, cell, complete=True), cell))
    og.write_dict_csv(out/'comparisons.csv', records)
    lines = ['# 결정 20 독립 seed 재검증 (크로스체크 전 초안)', '',
        '15셀 × 고정 후보 5개 × seed 4–8 = 375회; 5초·80 MHz. 사전 고정 비교쌍 7개. 새 seed에서 최선을 선택하지 않았다.',
        'K1은 지연 열세/BE 합계 비용/VO 폐기 조건, K2는 해당 비교쌍의 열세 미검출(동등성 입증 아님), K3는 넓은 CI다.',
        'K1(i)는 전역 최선이 아닌 사전 고정 기준 대비다. BE 없는 셀은 비용 미정이며 절대 ms를 함께 보고한다. 다중 비교 보정 없음(7비교쌍 × 15셀 = 명목 비교 105개, 개별 CI95).',
        f"계획 SHA256 `{sha256(plan_path)}`; 원 실행 `{manifest['original_execution_source']}`; 이번 실행 SHA `{manifest['execution_git_sha']}`.", '',
        '| STA/VO/B | 후보 − 기준 | 후보 p95 ms [CI95] | paired Δ ms [CI95] | 상대 % | K1(i/ii/BE/drop) | K2 | K3 |',
        '|---|---|---|---|---|---|---|---|']
    for r in records:
        ci = lambda p: f"{r[p+'_mean']/1000:.4f} [{r[p+'_ci95_low']/1000:.4f}, {r[p+'_ci95_high']/1000:.4f}]"
        flags = '/'.join(str(r[k]) for k in ('k1_i_pair','k1_ii_default','k1_be_total','k1_vo_drop'))
        rel = '미정' if r['relative_reference_pct'] is None else f"{r['relative_reference_pct']:.2f}"
        lines.append(f"| {r['num_sta']}/{r['num_vo']}/{r['vo_msdu_bytes']} | {r['candidate']} − {r['reference']} | {ci('p95_us')} | {ci('delta_reference_us')} | {rel} | {flags} | {r['k2_pair_latency_no_k1']} | {r['k3_wide_ci']} |")
    (out/'summary.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    write_json(out/'summary_manifest.json',dict(plan_sha256=sha256(plan_path),
        run_manifest_sha256=sha256(out/'run_manifest.json'), rows=len(records),
        comparisons_sha256=sha256(out/'comparisons.csv'), summary_sha256=sha256(out/'summary.md')))
    print(f"{len(records)}개 비교쌍 통계: {out/'summary.md'}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('plan','run','summarize','merge'))
    parser.add_argument('--plan',type=Path,default=DEFAULT_PLAN)
    parser.add_argument('--out',type=Path,default=DEFAULT_OUT)
    parser.add_argument('--workers',type=int,default=12)
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--dry-run',action='store_true')
    parser.add_argument('--cells',help='쉼표 구분 셀 ID; run에서만 사용')
    parser.add_argument('--run-manifest','--manifest-name',dest='manifest_name',default='run_manifest.json',help='run manifest 파일명')
    parser.add_argument('--manifests',nargs='+',type=Path,help='merge에 사용할 source manifest 또는 디렉터리')
    args = parser.parse_args(argv)
    if args.action == 'plan':
        if args.plan.exists():
            load_plan(args.plan)
        else:
            write_json(args.plan, make_plan())
        print(f'{args.plan}: {sha256(args.plan)}')
    elif args.action == 'run':
        run_plan(args.plan,args.out,args.workers,resume=args.resume,dry_run=args.dry_run,
            cell_ids=args.cells,manifest_name=args.manifest_name)
    elif args.action == 'summarize':
        summarize(args.plan,args.out)
    else:
        if not args.manifests or len(args.manifests) < 2:
            parser.error('merge에는 둘 이상의 --manifests 경로가 필요하다')
        merge_manifests(args.plan,args.out,args.manifests)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

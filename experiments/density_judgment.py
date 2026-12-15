"""P-EDCA 밀도 CSV의 paired 분석 — 표 1~3과 K1/K2/K3 근거를 재생성한다.

16 STA·VO 4/8/12/16·표준 BUG-17 모델, 결정 15. 기본 CLI는 72조합 × seed 1/2/3을
완전히 요구한다. 통계는 seed 단위이며 지렛대 대비도 먼저 같은 seed 안에서 평균낸다.
이득 %·조합 동률 순서는 oracle_grid와 같고 CI95는 하네스 mean_ci95를 직접 쓴다.
DS 점유 환산은 지시된 DS 수 × Duration 81 us / 에피소드 길이이며, 44 us PPDU의 실제
공중 시간이나 동시 DS-CTS를 합친 채널 점유율이 아니다(REFERENCES §37.2.2 ¶2).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from experiments import oracle_grid as og
from pedca_sim.harness.report import mean_ci95

DENSITIES = (4, 8, 12, 16)
SEEDS = (1, 2, 3)
FIXED = ('a2_cw3-7_ds0_p4_q1', 'a2_cw1-3_ds0_p4_q1')
MAIN = 'worst_vo_p95_us'
DS_DURATION_US = 81  # REFERENCES §37.2.2 ¶2, DESIGN-agent-policy §6.5의 환산식.
METRICS = ('ds_transmitted', 'ds_conversion_pct', 'ds_occupancy_pct', 'be_txops',
           'be_txops_sta', 'be_txops_ap', 'ap_txop_share', 'jain_vo_mean_latency',
           'drops_total', 'vo_drops_total', 'worst_vo_p99_us')


def avg(values):
    values = list(values)
    return sum(values) / len(values)


def ratio(numerator, denominator):
    """기준 0인 상대값은 정의되지 않음. 0%로 채우지 않는다."""
    return numerator / denominator * 100 if denominator else math.nan


def ci_fields(prefix, values):
    return {prefix + '_' + key: val for key, val in mean_ci95(values).items()}


def validate_kpi_values(row, context='CSV'):
    """AP 몫 NaN은 BE 송신이 전부 0인 경우에만 공식 미정값으로 허용한다."""
    be_keys = ('be_txops', 'be_txops_sta', 'be_txops_ap')
    no_be = all(isinstance(row.get(key), (int, float)) and math.isfinite(row[key]) and row[key] == 0
                for key in be_keys)
    for metric in og.ORACLE_KPI_KEYS:
        value = row[metric]
        if isinstance(value, (int, float)) and math.isfinite(value):
            continue
        if metric == 'ap_txop_share' and no_be and isinstance(value, float) and math.isnan(value):
            continue
        raise ValueError(f'{context}: {metric}이 유한하지 않다')


def paired(candidate, reference, seeds, metric=MAIN):
    """seed를 명시적으로 조인해 후보−기준 차이를 계산한다."""
    return mean_ci95([candidate[s][metric] - reference[s][metric] for s in seeds])


def derived(row):
    out = dict(row)
    out['ds_conversion_pct'] = ratio(row['pedca_txops'], row['ds_transmitted'])
    out['ds_occupancy_pct'] = row['ds_transmitted'] * DS_DURATION_US / row['episode_us'] * 100
    out['drops_total'] = row['drops_retry'] + row['drops_lifetime']
    out['vo_drops_total'] = row['vo_drops_retry'] + row['vo_drops_lifetime']
    return out


def validate_rows(rows, density, combos, seeds):
    """누락·중복·다른 조건을 거부한다. 합성 테스트만 작은 combos를 넘긴다."""
    if len(seeds) < 2 or len(set(seeds)) != len(seeds):
        raise ValueError("CI95에는 중복 없는 seed가 2개 이상 필요하다")
    expected = {(c.label, seed) for c in combos for seed in seeds}
    seen = set()
    for r in rows:
        key = (r['combo'], r['seed'])
        if key in seen:
            raise ValueError(f'VO {density}: 중복 조합/seed {key}')
        seen.add(key)
        if (r['num_sta'], r['num_vo'], r['cfg_num_pedca'], r['episode_us'],
            r['vo_msdu_bytes'], r['bandwidth_mhz']) != (16, density, density, 5_000_000, 160, 80):
            raise ValueError(f'VO {density}: 밀도/에피소드/MSDU/대역폭/되읽기 불일치 {key}')
        c = og.Combo(**{k: r[k] for k in og.PARAM_COLUMNS})
        if (c.label != r['combo'] or r['cfg_sta_view'] != c.label or
            r['cfg_pedca_aifsn'] != c.aifsn or
            r['cfg_ap_edca_cwmax_be'] != 63):
            raise ValueError(f'VO {density}: 조합/되읽기 불일치 {key}')
        if r['grid'] != 'coarse' or r['is_default'] != (c == og.DEFAULT_COMBO):
            raise ValueError(f'VO {density}: 그리드/기본값 표시 불일치 {key}')
        validate_kpi_values(r, f'VO {density}: {key}')
        if r[MAIN] < 0:
            raise ValueError(f'VO {density}: {key}의 {MAIN}은 음수일 수 없다')
    if seen != expected:
        raise ValueError(f'VO {density}: 조합×seed 불완전 (누락 {len(expected-seen)}, 초과 {len(seen-expected)})')
    if not {og.DEFAULT_COMBO.label, *FIXED} <= {c.label for c in combos}:
        raise ValueError('기본값과 두 고정 권고가 필요하다')


def analyze_density(rows, density, combos, seeds):
    """한 밀도의 표·지렛대·비용·판정용 원시 조건을 만든다. 연구 결정은 변경하지 않는다."""
    validate_rows(rows, density, combos, seeds)
    baseline_values = [r[MAIN] for r in rows if r['combo'] == og.DEFAULT_COMBO.label]
    if avg(baseline_values) <= 0:
        raise ValueError('기본값 평균 p95가 0 이하라 상대 이득을 판정할 수 없다')
    stats = og.combo_stats(rows, combos, [16], seeds)[16]
    order = og.ranked(stats)
    best, best_a2 = order[0], og.best_of(stats, lambda c: c.aifsn == 2)
    indexed = {c.label: {r['seed']: derived(r) for r in rows if r['combo'] == c.label} for c in combos}
    baseline = stats[og.DEFAULT_COMBO.label]
    table1 = []
    for role, label in [('기본값', baseline.combo.label), ('전체 최선', best.combo.label),
                        ('AIFSN 2 최선', best_a2.combo.label), *[('고정 권고', x) for x in FIXED]]:
        stat = stats[label]
        item = dict(num_vo=density, role=role, combo=label, rank=order.index(stat)+1,
                    gain_pct=stat.gain_pct, **ci_fields('p95_us', [stat.rows[s][MAIN] for s in seeds]))
        for name, ref in [('default', baseline), ('best', best), ('best_a2', best_a2)]:
            delta = paired(stat.rows, ref.rows, seeds)
            item.update({f'delta_{name}_us_{k}': v for k, v in delta.items()})
            item[f'relative_{name}_pct'] = ratio(delta['mean'], ref.worst['mean'])
        table1.append(item)
    # 상위 8개의 합집합 순위표를 만들 수 있도록 모든 조합 순위를 보존한다.
    ranks = [dict(num_vo=density, rank=i+1, combo=s.combo.label,
                  p95_mean_us=s.worst['mean'], gain_pct=s.gain_pct) for i, s in enumerate(order)]
    levers = []
    for qsrc in sorted({c.qsrc_threshold for c in combos}):
        group = [stats[c.label] for c in combos if c.qsrc_threshold == qsrc]
        gains = [avg((baseline.rows[s][MAIN]-x.rows[s][MAIN])/baseline.worst['mean']*100
                     for x in group) for s in seeds]
        levers.append(dict(num_vo=density, contrast=f'QSRC {qsrc} 평균 이득', unit='%', pairs=len(group),
                           **ci_fields('effect', gains)))
    for label, field, low, high in [('QSRC 1: PSRC 4−1', 'psrc_threshold', 1, 4),
                                   ('QSRC 1: CW 1/3−3/7', 'cw', (3, 7), (1, 3))]:
        pairs = []
        for c in combos:
            if c.qsrc_threshold != 1:
                continue
            current = (c.cwmin, c.cwmax) if field == 'cw' else getattr(c, field)
            if current != low:
                continue
            other = c.with_(**({'cwmin': high[0], 'cwmax': high[1]} if field == 'cw' else {field: high}))
            if other.label in stats:
                pairs.append((c.label, other.label))
        if pairs:
            values = [avg(indexed[b][s][MAIN]-indexed[a][s][MAIN] for a,b in pairs) for s in seeds]
            levers.append(dict(num_vo=density, contrast=label, unit='us', pairs=len(pairs),
                               **ci_fields('effect', values)))
    # 평균 단면이 고정 권고 두 개의 차이를 가리지 않도록 직접 대비도 함께 싣는다.
    specific = [('고정 권고: CW 1/3−3/7 (AIFSN 2·PSRC 4·QSRC 1)', FIXED[0], FIXED[1])]
    for lo, hi in ((1, 3), (3, 7)):
        first = og.DEFAULT_COMBO.with_(cwmin=lo, cwmax=hi, qsrc_threshold=1)
        last = first.with_(psrc_threshold=4)
        specific.append((f'PSRC 4−1 (AIFSN 2·CW {lo}/{hi}·QSRC 1)', first.label, last.label))
    for label, first, last in specific:
        if first in indexed and last in indexed:
            values = [indexed[last][s][MAIN] - indexed[first][s][MAIN] for s in seeds]
            levers.append(dict(num_vo=density, contrast=label, unit='us', pairs=1,
                               **ci_fields('effect', values)))
    costs, conditions = [], []
    for label in FIXED:
        candidate = indexed[label]
        ref = indexed[baseline.combo.label]
        for metric in METRICS:
            vals, refs = [candidate[s][metric] for s in seeds], [ref[s][metric] for s in seeds]
            costs.append(dict(num_vo=density, combo=label, metric=metric,
                              **ci_fields('value', vals), **ci_fields('baseline', refs),
                              **ci_fields('delta', [a-b for a,b in zip(vals,refs)]),
                              change_pct=ratio(avg(vals)-avg(refs), avg(refs))))
        row = next(r for r in table1 if r['role']=='고정 권고' and r['combo']==label)
        gap = paired(candidate, indexed[best.combo.label], seeds)
        vs_default = paired(candidate, ref, seeds)
        role_costs = {m: next(x['change_pct'] for x in costs if x['combo']==label and x['metric']==m)
                      for m in ('be_txops', 'be_txops_sta', 'be_txops_ap')}
        conditions.append(dict(num_vo=density, combo=label,
            k1_i=gap['ci95_low']>0 and row['relative_best_pct']>=10,
            k1_ii=row['gain_pct']<=0 and vs_default['ci95_low']>0,
            k1_be_total=role_costs['be_txops']<=-10,
            k1_be_sta=role_costs['be_txops_sta']<=-10,
            k1_be_ap=role_costs['be_txops_ap']<=-10,
            k1_vo_drop=any(candidate[s]['vo_drops_total']>0 for s in seeds),
            k2_latency=(gap['ci95_low']<=0<=gap['ci95_high']) or row['relative_best_pct']<10,
            k3_wide_ci=(gap['ci95_high']-gap['ci95_low'])>abs(gap['mean']),
            gap_mean_us=gap['mean'], gap_ci_low_us=gap['ci95_low'], gap_ci_high_us=gap['ci95_high'],
            relative_best_pct=row['relative_best_pct'], **{m+'_change_pct': v for m,v in role_costs.items()}))
    return table1, levers, ranks, costs, conditions


def classify(conditions, *, be_scope, wide_ci_priority):
    """저자의 기준 해석을 인자로 고정한다. 두 정책별 밀도 판정을 반환한다."""
    out = []
    for label in FIXED:
        rows = [c for c in conditions if c['combo']==label]
        for c in rows:
            cost = c['k1_be_total'] if be_scope=='total' else c['k1_be_sta'] or c['k1_be_ap']
            if c['k1_i'] or c['k1_ii'] or cost or c['k1_vo_drop']:
                verdict = 'K1'
            elif c['k3_wide_ci'] and wide_ci_priority=='K3':
                verdict = 'K3'
            elif c['k2_latency']:
                verdict = 'K2'
            else:
                verdict = 'K3'
            out.append(dict(c, verdict=verdict))
    return out


def fmt(value, digits=3):
    return '—' if not math.isfinite(value) else f'{value:.{digits}f}'


def ci_text(row, prefix, scale=1, digits=3):
    return f"{fmt(row[prefix+'_mean']/scale,digits)} [{fmt(row[prefix+'_ci95_low']/scale,digits)}, {fmt(row[prefix+'_ci95_high']/scale,digits)}]"


def markdown_table(headers, rows):
    return '\n'.join(['| '+' | '.join(headers)+' |', '| '+' | '.join('---' for _ in headers)+' |',
                       *['| '+' | '.join(map(str,r))+' |' for r in rows]])


def render(t1, levers, ranks, costs, conditions, *, seeds, be_scope, wide_ci_priority):
    lines = ['# P-EDCA 밀도 paired 분석', '',
             f'16 STA, VO {list(DENSITIES)}, seed {list(seeds)}, 5 s, 80 MHz, VO MSDU 160 B. BUG-17 뒤 표준 모델.',
             '16 STA를 고정하므로 VO/P-EDCA 4→16과 함께 비-VO BE STA는 12→0으로 줄어든다. 순수한 멤버십 효과만 분리한 실험은 아니다.',
             'CI95는 seed 간 t 분포(mean_ci95), seed 3개면 t=4.303. paired Δ는 같은 seed의 후보−기준.',
             '이득 %=(기본값 평균−후보 평균)/기본값 평균×100. 상대 차이 %=paired Δ 평균/기준 평균×100.',
             '전체 최선과 AIFSN 2 최선은 같은 seed로 선택했으므로 선택 편향이 있다. AIFSN 1도 표준 모델이다.', '',
             '## 표 1 — 밀도별 기본값·최선·고정 권고', '',
             markdown_table(['VO','역할','조합','순위','최악 p95 ms [CI95]','이득 %',
                             '후보−전체 최선 ms [CI95]','상대 차이 %','후보−AIFSN 2 최선 ms [CI95]','상대 차이 %'],
                            [[r['num_vo'],r['role'],f"`{r['combo']}`",r['rank'],ci_text(r,'p95_us',1000),
                              fmt(r['gain_pct'],2),ci_text(r,'delta_best_us',1000),fmt(r['relative_best_pct'],2),
                              ci_text(r,'delta_best_a2_us',1000),fmt(r['relative_best_a2_pct'],2)] for r in t1]), '',
             '## 표 2a — 지렛대 추세', '',
             'QSRC별 이득은 해당 QSRC의 모든 조합을 같은 가중치로 평균한다. PSRC·CW 대비는 QSRC 1에서 나머지 축이 같은 쌍을 먼저 seed 안에서 평균한다.',
             'PSRC 4−1, CW 1/3−3/7은 음수면 앞 설정이 p95를 줄인다. 이득 %는 양수면 개선이다. 조합 수를 표본 수로 쓰지 않는다. 고정 권고끼리의 CW 대비와 AIFSN 2·각 권고 CW에서의 PSRC 대비도 별도로 싣는다.', '',
             markdown_table(['VO','대비','맞춘 조합 수','효과 [CI95]','단위'],
                            [[r['num_vo'],r['contrast'],r['pairs'],ci_text(r,'effect',1000 if r['unit']=='us' else 1),
                              'ms' if r['unit']=='us' else '%'] for r in levers]), '',
             '## 표 2b — 밀도별 상위 8 조합 합집합 순위', '']
    selected = list(dict.fromkeys(r['combo'] for r in ranks if r['rank']<=8))
    index={(r['num_vo'],r['combo']):r for r in ranks}
    lines += [markdown_table(['조합', *[f'VO {v}: 순위 · ms · 이득 %' for v in DENSITIES]],
                 [[f'`{name}`', *[f"{index[v,name]['rank']} · {fmt(index[v,name]['p95_mean_us']/1000)} · {fmt(index[v,name]['gain_pct'],2)}"
                                   for v in DENSITIES]] for name in selected]), '',
              '## 표 3 — 공격의 대가 (기본값 대비)', '',
              'DS 전환율은 seed별 P-EDCA TXOP/DS-CTS×100의 평균이다. DS 점유 환산은 DS-CTS×81 µs/5 s×100이며, 동시 송신을 합친 실제 점유율이 아니다.',
              'BE TXOP 합계=STA+AP. VO 16에서는 비-VO STA가 없고 AP도 비-VO 목적지 BE만 취급하므로 STA·AP·합계 BE TXOP가 모두 0이다. 이때 BE 상대 변화와 AP TXOP 몫은 정의되지 않아 —로 표시한다. 폐기는 retry+lifetime 합이다. AP 몫 변화는 비율의 차이다.', '']
    for metric in METRICS:
        group=[r for r in costs if r['metric']==metric]
        scale=1000 if metric.endswith('_us') else 1
        lines += [f'### {metric}'+(' (ms)' if scale==1000 else ''), '',
                  markdown_table(['VO','권고','기본값 [CI95]','권고 [CI95]','paired Δ [CI95]','변화 %'],
                    [[r['num_vo'],f"`{r['combo']}`",ci_text(r,'baseline',scale),ci_text(r,'value',scale),
                      ci_text(r,'delta',scale),fmt(r['change_pct'],2)] for r in group]), '']
    lines += ['## 판정 조건 감사', '',
              'K2는 동등성 입증이 아니라 현재 표본에서 열세 미확인이다. 넓은 CI는 별도 한계로 보고한다. 저자 2026-10-28 답: “합계로 판정, STA·AP는 별도 경고”, “K2 판정과 넓은 CI 한계를 함께 보고”.',
              f'BE 비용 기준={be_scope}; K2와 넓은 CI가 겹치면 {wide_ci_priority} 우선. CI 폭=상한−하한, 효과 크기=|paired Δ 평균|. K1 충족 시 우선한다.', '',
              markdown_table(['VO','권고','K1(i)','K1(ii)','BE 합계/STA/AP −10%','VO 폐기','K2 지연조건','K3 넓은 CI','판정'],
                [[r['num_vo'],f"`{r['combo']}`",r['k1_i'],r['k1_ii'],
                  f"{r['k1_be_total']}/{r['k1_be_sta']}/{r['k1_be_ap']}",r['k1_vo_drop'],r['k2_latency'],
                  r['k3_wide_ci'],r['verdict']] for r in conditions]), '']
    return '\n'.join(lines)


def write_csv(path, rows):
    with path.open('w', newline='', encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)


def validate_run_manifest(path, sources):
    """실행 기록과 분석 CSV의 경로·해시·커밋 계보를 연결한다."""
    raw = path.read_bytes()
    manifest = json.loads(raw)
    if not isinstance(manifest, dict):
        raise ValueError(f'{path}: 실행 manifest 최상위는 객체여야 한다')
    commit = manifest.get('commit')
    source_hashes = manifest.get('source_sha256')
    runs = manifest.get('runs')
    preflight = manifest.get('preflight')
    if not isinstance(commit, str) or not commit.strip():
        raise ValueError(f'{path}: commit이 비어 있거나 없다')
    if not isinstance(source_hashes, dict) or not source_hashes:
        raise ValueError(f'{path}: source_sha256가 비어 있거나 객체가 아니다')
    if any(not isinstance(name, str) or not name or not isinstance(digest, str) or
           not re.fullmatch(r'[0-9a-f]{64}', digest) for name, digest in source_hashes.items()):
        raise ValueError(f'{path}: source_sha256 항목이 올바른 SHA-256이 아니다')
    if not isinstance(runs, list):
        raise ValueError(f'{path}: runs가 배열이 아니다')
    if not isinstance(preflight, list):
        raise ValueError(f'{path}: preflight가 배열이 아니다')
    preflight_vo = set()
    for item in preflight:
        if (not isinstance(item, dict) or isinstance(item.get('num_vo'), bool) or
            not isinstance(item.get('num_vo'), int) or not isinstance(item.get('config_summary'), dict)):
            raise ValueError(f'{path}: preflight 항목이 불완전하다')
        vo = item['num_vo']
        summary = item['config_summary']
        if (summary.get('num_bss') != 1 or summary.get('num_sta') != [16] or
            summary.get('num_vo') != [vo] or summary.get('num_pedca') != [vo] or
            summary.get('legacy_ds_slot_aifsn') != [False] or summary.get('phy_model') != 'ideal'):
            raise ValueError(f'{path}: VO {vo} preflight readback이 이번 표준 모델 조건과 다르다')
        preflight_vo.add(vo)
    if preflight_vo != set(DENSITIES):
        raise ValueError(f'{path}: preflight VO 집합이 예상과 다르다')

    for item in runs:
        required = ('commit', 'num_vo', 'out', 'started_kst')
        if not isinstance(item, dict) or any(key not in item for key in required):
            raise ValueError(f'{path}: 실행 항목에 최소 계보 필드가 없다')
        if (not isinstance(item['commit'], str) or not item['commit'].strip() or
            isinstance(item['num_vo'], bool) or not isinstance(item['num_vo'], int) or
            item['num_vo'] not in DENSITIES or
            not isinstance(item['out'], str) or not item['out'] or
            not isinstance(item['started_kst'], str) or not item['started_kst']):
            raise ValueError(f'{path}: 실행 항목의 계보 필드 형식이 잘못됐다')
        if not Path(item['out']).is_absolute():
            raise ValueError(f'{path}: 실행 출력 경로는 절대 경로여야 한다')
        if 'returncode' in item and (isinstance(item['returncode'], bool) or not isinstance(item['returncode'], int)):
            raise ValueError(f'{path}: 실행 returncode 형식이 잘못됐다')
        if 'finished_kst' in item and (not isinstance(item['finished_kst'], str) or not item['finished_kst']):
            raise ValueError(f'{path}: 실행 finished_kst 형식이 잘못됐다')
        if 'wall_s' in item and (isinstance(item['wall_s'], bool) or
                                 not isinstance(item['wall_s'], (int, float)) or
                                 not math.isfinite(item['wall_s']) or item['wall_s'] < 0):
            raise ValueError(f'{path}: 실행 wall_s 형식이 잘못됐다')
        if 'runs_sha256' in item and (not isinstance(item['runs_sha256'], str) or
                                      not re.fullmatch(r'[0-9a-f]{64}', item['runs_sha256'])):
            raise ValueError(f'{path}: 실행 runs_sha256 형식이 잘못됐다')

    for source in sources:
        csv_path = Path(source['path']).resolve()
        matches = [item for item in runs
                   if (Path(item['out']).resolve() / 'runs.csv') == csv_path]
        if not matches:
            raise ValueError(f'{path}: 대응하는 실행 기록이 없다: {csv_path}')
        last = matches[-1]
        if any(key not in last for key in ('returncode', 'finished_kst', 'wall_s', 'runs_sha256')):
            raise ValueError(f'{path}: 마지막 실행 항목이 미완료 상태다: {csv_path}')
        if last['returncode'] != 0:
            raise ValueError(f'{path}: 마지막 실행이 성공하지 않았다: {csv_path}')
        if last['commit'] != commit:
            raise ValueError(f'{path}: 실행 커밋이 top-level commit과 다르다: {csv_path}')
        if last['num_vo'] != source['num_vo']:
            raise ValueError(f'{path}: 실행 num_vo가 CSV 밀도와 다르다: {csv_path}')
        if last['runs_sha256'] != source['sha256']:
            raise ValueError(f'{path}: 실행 runs_sha256와 분석 CSV SHA-256이 다르다: {csv_path}')
    return dict(path=str(path.resolve()), sha256=hashlib.sha256(raw).hexdigest(),
                commit=commit, source_sha256=source_hashes, runs=runs, preflight=preflight)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent/'results')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--run-manifest',type=Path,help='실행 드라이버의 실행·소스 계보 JSON')
    p.add_argument('--seeds',type=og._int_list,default=list(SEEDS))
    p.add_argument('--be-scope',choices=['total','either'],default='total', help='저자 2026-10-28: 합계로 판정, STA·AP는 별도 경고')
    p.add_argument('--wide-ci-priority',choices=['K2','K3'],default='K2', help='저자 2026-10-28: K2 판정과 넓은 CI 한계를 함께 보고')
    args=p.parse_args(argv)
    combined=[[] for _ in range(5)]; sources=[]
    try:
        for v in DENSITIES:
            path=args.root/f'oracle_grid_density_vo{v}'/'runs.csv'
            rows,bad=og.load_runs(path)
            if bad:
                raise ValueError(f'{path}: 깨진 행 {bad}개. 판정하지 않는다')
            result=analyze_density(rows,v,og.coarse_grid(),args.seeds)
            for target,part in zip(combined,result): target.extend(part)
            sources.append(dict(path=str(path.resolve()),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                rows=len(rows),num_vo=v))
        run_manifest = validate_run_manifest(args.run_manifest, sources) if args.run_manifest else None
    except (ValueError,KeyError,OSError) as exc:
        p.error(str(exc))
    t1,levers,ranks,costs,conditions=combined
    verdicts=classify(conditions,be_scope=args.be_scope,wide_ci_priority=args.wide_ci_priority)
    args.out.mkdir(parents=True,exist_ok=True)
    for name,rows in [('table1',t1),('table2_levers',levers),('table2_ranks',ranks),('table3_costs',costs),('criteria',verdicts)]:
        write_csv(args.out/(name+'.csv'),rows)
    text=render(t1,levers,ranks,costs,verdicts,seeds=args.seeds,be_scope=args.be_scope,wide_ci_priority=args.wide_ci_priority)
    (args.out/'summary.md').write_text(text,encoding='utf-8')
    (args.out/'manifest.json').write_text(json.dumps(dict(sources=sources,seeds=args.seeds,
        be_scope=args.be_scope,wide_ci_priority=args.wide_ci_priority,
        lineage='verified' if run_manifest else 'unverified', run_manifest=run_manifest,
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()),ensure_ascii=False,indent=2)+'\n')
    print(text)
    return 0


if __name__=='__main__':
    raise SystemExit(main())

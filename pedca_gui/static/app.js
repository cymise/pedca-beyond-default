"use strict";
/* 브라우저 쪽. 그림은 전부 서버가 SVG로 만들어 보낸다 —
   화면에 보이는 것과 PDF로 내보내는 것이 같은 코드에서 나와야 하기 때문이다.
   여기서 하는 일은 (1) 명세 만들기 (2) 세션 제어 (3) 표 그리기 (4) 선택 처리다.

   폼의 규칙 셋:
     - **빈 칸은 키를 보내지 않는다** = 시뮬레이터 기본값. 그래서 lifetime이나
       TXOP 무작위화가 기본 off로 남는다 (명세 규칙, pedca_gui/scenario.py).
     - **AC별 테이블은 네 AC 전부 보낸다.** 부분 dict는 config가 거부한다
       (`ap_edca=EdcaConfig(cwmax={"BE":63})` 같은 실수를 잡는 검사).
     - 시뮬레이터의 기본값·AC 목록을 여기 적어 두지 않는다. `/api/defaults`의
       `form`에서 받아 쓴다 — 적어 두면 시뮬레이터가 바뀔 때 조용히 갈라진다. */

const $ = (id) => document.getElementById(id);
const BSS_COLOURS = ["#0072B2", "#009E73", "#E69F00", "#56B4E9", "#CC79A7",
                     "#D55E00", "#000000", "#F0E442"];

const state = {
  presets: [], scenarioPresets: [], form: null, defaultSpec: null,
  bss: [], sessionId: null, simTimeUs: 0,
  selected: null, apIds: [], polling: null, lastPreview: null, lastResults: null,
  scenario: null, activeScenario: null, scenarioParams: {},
  // BSS 카드에서 펼쳐 둔 절. 키는 `${BSS 번호}:${절}` (sectionKey, 아래 "접힌 절").
  openSections: new Set(),
};

/* -------------------------------------------------------------- 경로 유틸 */
function getPath(obj, path) {
  return path.split(".").reduce((o, k) => (o === undefined || o === null ? o : o[k]), obj);
}
function setPath(obj, path, value) {
  const keys = path.split(".");
  let node = obj;
  keys.slice(0, -1).forEach((k) => {
    if (typeof node[k] !== "object" || node[k] === null) node[k] = {};
    node = node[k];
  });
  node[keys[keys.length - 1]] = value;
}
function delPath(obj, path) {
  const keys = path.split(".");
  let node = obj;
  for (const k of keys.slice(0, -1)) {
    if (typeof node[k] !== "object" || node[k] === null) return;
    node = node[k];
  }
  delete node[keys[keys.length - 1]];
}
/** 빈 객체를 지운다 — `{"edca": {}}`를 보내면 "기본값"과 같지만 명세가 시끄러워진다. */
function pruneEmpty(obj) {
  Object.keys(obj).forEach((k) => {
    const v = obj[k];
    if (v && typeof v === "object" && !Array.isArray(v)) {
      pruneEmpty(v);
      if (Object.keys(v).length === 0) delete obj[k];
    }
  });
  return obj;
}

/* ---------------------------------------------------------------- 폼 조각 */
function numInput(path, value, placeholder, extra) {
  const v = value === undefined || value === null ? "" : value;
  return `<input type="number" data-path="${path}" value="${v}"
    placeholder="${placeholder === undefined ? "" : placeholder}" ${extra || ""}>`;
}
function checkbox(path, checked, text) {
  return `<label class="inline"><input type="checkbox" data-path="${path}"
    ${checked ? "checked" : ""}> ${text}</label>`;
}
function acSetBoxes(setPathName, selected, acs) {
  return acs.map((ac) => `<label class="inline"><input type="checkbox"
    data-set="${setPathName}" value="${ac}" ${selected.includes(ac) ? "checked" : ""}>
    ${ac}</label>`).join(" ");
}

/** AC별 EdcaConfig 표. `prefix`는 "edca" 또는 "ap_edca". */
function edcaTable(prefix, edca, meta) {
  const acs = meta.ac_list;
  const d = meta.edca_defaults;
  const e = edca || {};
  const rows = acs.map((ac) => {
    const span = (e.txop_limit_random || {})[ac] || {};
    const lo = Array.isArray(span) ? span[0] : span.lo;
    const hi = Array.isArray(span) ? span[1] : span.hi;
    return `<tr>
      <td>${ac}</td>
      <td>${numInput(`${prefix}.aifsn.${ac}`, (e.aifsn || {})[ac], d.aifsn[ac])}</td>
      <td>${numInput(`${prefix}.cwmin.${ac}`, (e.cwmin || {})[ac], d.cwmin[ac])}</td>
      <td>${numInput(`${prefix}.cwmax.${ac}`, (e.cwmax || {})[ac], d.cwmax[ac])}</td>
      <td>${numInput(`${prefix}.txop_limit.${ac}`, (e.txop_limit || {})[ac], d.txop_limit[ac])}</td>
      <td>${numInput(`${prefix}.msdu_lifetime_us.${ac}`, (e.msdu_lifetime_us || {})[ac], "off")}</td>
      <td>${numInput(`${prefix}.txop_limit_random.${ac}.lo`, lo, "lo")}</td>
      <td>${numInput(`${prefix}.txop_limit_random.${ac}.hi`, hi, "hi")}</td>
    </tr>`;
  }).join("");
  return `
    <table class="edca"><thead><tr>
      <th>AC</th><th>AIFSN</th><th>CWmin</th><th>CWmax</th>
      <th>TXOP limit</th><th>lifetime µs</th><th colspan="2">TXOP 무작위화</th>
    </tr></thead><tbody>${rows}</tbody></table>
    <div class="small">빈 칸 = 시뮬레이터 기본값(placeholder). AIFSN·CW는 한 칸만
      고쳐도 <strong>네 AC 전부</strong> 보낸다 — 부분 dict는 거부된다.
      ${prefix === "edca" ? "AIFSN의 VO·BE는 AGILE 모드가 덮어쓴다." : ""}</div>
    <div class="chips">
      <span class="small">A-MPDU (BA) AC:</span>
      ${acSetBoxes(`${prefix}.block_ack_acs`, (e.block_ack_acs || []), acs)}
    </div>
    <div class="row">
      <div><label>BA buffer size</label>
        ${numInput(`${prefix}.ba_buffer_size`, e.ba_buffer_size, d.ba_buffer_size)}</div>
      <div><label>short retry limit</label>
        ${numInput(`${prefix}.short_retry_limit`, e.short_retry_limit, d.short_retry_limit)}</div>
    </div>
    ${checkbox(`${prefix}.multi_exchange`, !!e.multi_exchange, "TXOP 내 다중 교환")}
    ${checkbox(`${prefix}.txop_sharing`, !!e.txop_sharing, "TXOP sharing (higher AC)")}
    <div class="small">BA를 켠 AC는 <strong>lifetime이 필수</strong>다(§10.23.2.12.1 —
      BA 하에서는 retry 폐기가 없다). 다중 교환은 BA가, sharing은 다중 교환이 전제다.
      기본 lifetime 상수는 ${meta.msdu_lifetime_default_us} µs.</div>`;
}

/** 새 플로우 한 줄. **기본값을 채워서** 만든다 — 빈 칸으로 두면 필수 인자가 없어
    첫 미리보기가 에러로 뜨고, 사용자는 자기가 뭘 잘못했는지 모른다. */
function defaultFlow(kind, ac) {
  const def = state.form.flow_kinds.find((k) => k.kind === kind)
            || state.form.flow_kinds[0];
  const flow = { kind: def.kind, ac: ac || "VO", dither: def.dither_default };
  def.fields.forEach((f) => { flow[f.name] = f.default; });
  return flow;
}

function flowRow(listName, i, flow, meta) {
  const kind = flow.kind || "cbr";
  const def = meta.flow_kinds.find((k) => k.kind === kind) || meta.flow_kinds[0];
  const fields = def.fields.map((f) => `
    <div><label>${f.label}</label>
      ${numInput(`${listName}.${i}.${f.name}`, flow[f.name], f.default)}</div>`).join("");
  return `<div class="flow" data-flow="${listName}.${i}">
    <div class="row">
      <div><label>종류</label>
        <select data-path="${listName}.${i}.kind" data-structural="1">
          ${meta.flow_kinds.map((k) => `<option value="${k.kind}"
            ${k.kind === kind ? "selected" : ""}>${k.label}</option>`).join("")}
        </select></div>
      <div><label>AC</label>
        <select data-path="${listName}.${i}.ac">
          ${meta.ac_list.map((ac) => `<option value="${ac}"
            ${(flow.ac || "VO") === ac ? "selected" : ""}>${ac}</option>`).join("")}
        </select></div>
      <div style="align-self:end">
        <button data-drop-flow="${listName}.${i}">− 삭제</button></div>
    </div>
    <div class="row">${fields}</div>
    ${checkbox(`${listName}.${i}.dither`,
               flow.dither === undefined ? def.dither_default : flow.dither,
               "STA별 위상 디더")}
    <div class="small">${def.note}</div>
  </div>`;
}

function flowsSection(d, meta) {
  return meta.flow_lists.map((list) => {
    const items = d[list.name] || [];
    return `<div class="flow-list">
      <div class="bss-head"><strong>${list.label}</strong>
        <span class="spacer" style="flex:1"></span>
        <button data-add-flow="${list.name}">+ 플로우</button></div>
      ${items.map((f, i) => flowRow(list.name, i, f, meta)).join("")
        || '<div class="small">없음 — legacy 도착 과정을 쓴다</div>'}
    </div>`;
  }).join("");
}

function trafficSection(d, meta) {
  const t = d.traffic || {};
  const td = meta.traffic_defaults;
  const full = t.full_buffer_acs === undefined ? td.full_buffer_acs : t.full_buffer_acs;
  const dl = t.downlink_full_buffer_acs === undefined
    ? td.downlink_full_buffer_acs : t.downlink_full_buffer_acs;
  return `
    <div class="chips"><span class="small">업링크 full buffer AC:</span>
      ${acSetBoxes("traffic.full_buffer_acs", full, meta.ac_list)}</div>
    <div class="chips"><span class="small">AP 다운링크 full buffer AC:</span>
      ${acSetBoxes("traffic.downlink_full_buffer_acs", dl, meta.ac_list)}</div>
    ${checkbox("traffic.full_buffer_on_vo_stas",
               t.full_buffer_on_vo_stas === undefined
                 ? td.full_buffer_on_vo_stas : t.full_buffer_on_vo_stas,
               "VO STA에도 full buffer를 얹는다")}
    ${checkbox("traffic.full_buffer_with_flows",
               t.full_buffer_with_flows === undefined
                 ? td.full_buffer_with_flows : t.full_buffer_with_flows,
               "플로우 경로에도 full buffer를 얹는다")}
    <div class="row">
      <div><label>legacy VO 도착 최소 (µs)</label>
        ${numInput("traffic.vo_arrival_min", t.vo_arrival_min, td.vo_arrival_min)}</div>
      <div><label>최대 (µs)</label>
        ${numInput("traffic.vo_arrival_max", t.vo_arrival_max, td.vo_arrival_max)}</div>
    </div>
    <div class="row">
      <div><label>VO payload (B)</label>
        ${numInput("traffic.vo_payload_bytes", t.vo_payload_bytes, td.vo_payload_bytes)}</div>
      <div><label>MAC 헤더 (B)</label>
        ${numInput("traffic.mac_header_bytes", t.mac_header_bytes, td.mac_header_bytes)}</div>
    </div>
    <div class="warn small">AP는 <strong>ap_edca 없이는 포화 BE에서 굶는다</strong>
      (16 STA에서 BE 점유 1.1 %). 다운링크 지연은 <strong>AP의 통계</strong>이고
      결과의 집계 헬퍼는 AP를 제외한다. <strong>트래픽 설정은 시뮬레이터 생성 시
      캐시되므로 실행 중에는 바꿀 수 없다</strong> (GUIDE §5c).</div>`;
}

/* -------------------------------------------------- BSS 카드: 접힌 절 */
/* 절은 다섯이다 — bssRow의 `data-section`: pedca · edca · ap_edca · traffic · flows.
   구조가 바뀌면(플로우 추가·삭제·종류 변경, ap_edca 토글, BSS 추가·삭제, 프리셋)
   renderBssList가 카드를 통째로 다시 만들어 DOM의 open·스크롤·초점이 사라진다.
   펼침은 state.openSections에, 스크롤·초점은 renderBssList 한 번 동안만 들고 있다.
   tests/test_gui_server.py가 다섯 키가 app.js에 있는지 본다. */
const sectionKey = (i, name) => `${i}:${name}`;
function isSectionOpen(i, name) { return state.openSections.has(sectionKey(i, name)); }
function setSectionOpen(i, name, open) {
  if (open) state.openSections.add(sectionKey(i, name));
  else state.openSections.delete(sectionKey(i, name));
}
/** BSS `i`의 항목을 전부 지운다 ("− BSS"). */
function forgetSections(i) {
  Array.from(state.openSections).forEach((k) => {
    if (k.startsWith(`${i}:`)) state.openSections.delete(k);
  });
}

/** 폼 열의 스크롤 컨테이너 — style.css에서 aside가 스스로 스크롤한다 (overflow-y: auto). */
function formScroller() {
  return $("bssList").closest("aside") || document.scrollingElement;
}

/** 다시 그리기 전에 초점이 있던 칸을 (BSS 번호, data 키, 값)으로 적어 둔다.
    플로우 "− 삭제"는 그 줄이 사라지므로 같은 목록의 "+ 플로우"로 돌린다 — 같은 번호의
    삭제 버튼(= 한 칸 당겨진 다음 줄)에 두면 Enter 한 번에 엉뚱한 줄이 또 지워진다. */
function focusMark(host) {
  const el = document.activeElement;
  if (!el || !host.contains(el)) return null;
  const card = el.closest("[data-bss]");
  if (!card) return null;
  const d = el.dataset;
  if (d.path) return { bss: card.dataset.bss, key: "path", value: d.path };
  if (d.addFlow) return { bss: card.dataset.bss, key: "addFlow", value: d.addFlow };
  if (d.dropFlow) {
    return { bss: card.dataset.bss, key: "addFlow", value: d.dropFlow.split(".")[0] };
  }
  return null;
}
/** 적어 둔 칸이 새 카드에도 있으면 초점을 돌려준다. 없으면 조용히 넘어간다. */
function restoreFocus(host, mark) {
  if (!mark) return;
  const card = Array.from(host.children).find((c) => c.dataset.bss === mark.bss);
  if (!card) return;
  const target = Array.from(card.querySelectorAll("[data-path],[data-add-flow]"))
    .find((el) => el.dataset[mark.key] === mark.value);
  if (target) target.focus({ preventScroll: true });   // 스크롤은 호출자가 되돌린다
}

/* ---------------------------------------------------------------- 명세 */
function bssRow(i, data) {
  const d = data || {};
  const meta = state.form;
  const pd = meta.pedca_defaults;
  const div = document.createElement("div");
  div.className = "card bss";
  div.dataset.bss = String(i);
  div.style.padding = "7px 9px";
  div.innerHTML = `
    <div class="bss-head"><span class="dot" style="background:${BSS_COLOURS[i % 8]}"></span>
      <strong>BSS ${i}</strong>
      <span class="spacer" style="flex:1"></span>
      <label class="inline"><input type="checkbox" data-path="measured"
        ${d.measured !== false ? "checked" : ""}> measured</label>
    </div>
    <div class="row">
      <div><label>STA</label>${numInput("num_sta", d.num_sta, 8, 'min="1" max="99"')}</div>
      <div><label>VO</label>${numInput("num_vo", d.num_vo, 4, 'min="0"')}</div>
      <div><label>P-EDCA</label>${numInput("num_pedca", d.num_pedca, 2, 'min="0"')}</div>
    </div>
    <div class="row">
      <div><label>셀 반경 (m)</label>
        ${numInput("cell_radius_m", d.cell_radius_m, 5, 'step="0.5" min="0.5"')}</div>
      <div><label>AGILE</label><select data-path="agile_mode">
        <option value="off">off</option><option value="high">high</option>
        <option value="low">low</option>
      </select></div>
    </div>
    ${checkbox("pedca_enabled", d.pedca_enabled !== false, "P-EDCA 켬")}
    ${checkbox("paper_model", !!d.paper_model, "논문 모델 (게이트 끔, ds 63 µs)")}

    <details class="sub" data-section="pedca"><summary>P-EDCA (D2.0 손잡이)</summary>
      <div class="row">
        <div><label>QSRC threshold</label>
          ${numInput("qsrc_threshold", d.qsrc_threshold, pd.qsrc_threshold)}</div>
        <div><label>PSRC threshold</label>
          ${numInput("psrc_threshold", d.psrc_threshold, pd.psrc_threshold)}</div>
        <div><label>CWds</label>${numInput("cwds", d.cwds, pd.cwds)}</div>
      </div>
      <div class="row">
        <div><label>P-EDCA CWmin</label>${numInput("cwmin", d.cwmin, pd.cwmin)}</div>
        <div><label>CWmax</label>${numInput("cwmax", d.cwmax, pd.cwmax)}</div>
        <div><label>DS duration (µs)</label>
          ${numInput("ds_duration", d.ds_duration, pd.ds_duration)}</div>
      </div>
      ${checkbox("require_qsrc_gate",
                 d.require_qsrc_gate === undefined ? pd.require_qsrc_gate
                                                   : d.require_qsrc_gate,
                 "QSRC 게이트 (끄면 논문 모델)")}
      ${checkbox("randomize_ds_slot",
                 d.randomize_ds_slot === undefined ? pd.randomize_ds_slot
                                                   : d.randomize_ds_slot,
                 "DS 슬롯 랜덤화")}
      ${checkbox("enforce_psrc_limit",
                 d.enforce_psrc_limit === undefined ? pd.enforce_psrc_limit
                                                    : d.enforce_psrc_limit,
                 "PSRC 상한 강제")}
      <div class="row">
        <div><label>ICR 모드</label>${numInput("icr_mode", d.icr_mode, 0)}</div>
      </div>
      <div class="small">${meta.pedca_aifsn_note}. 0932 재현은 DS duration 97,
        D2.0 기본은 81이다.</div>
    </details>

    <details class="sub" data-section="edca"><summary>EDCA (AC별 · A-MPDU · TXOP)</summary>
      ${edcaTable("edca", d.edca, meta)}
    </details>

    <details class="sub" data-section="ap_edca"><summary>AP 전용 EDCA (ap_edca)</summary>
      ${checkbox("__ap_edca_on", !!d.ap_edca, "AP에 다른 EDCA를 준다")}
      <div class="small">EdcaConfig를 <strong>통째로 교체</strong>한다 —
        위 EDCA의 A-MPDU·lifetime·TXOP 무작위화는 AP에 넘어가지 않으므로 여기에도
        넣어야 한다. 1144r1은 AP CW 15/63.</div>
      <div id="apEdca${i}" style="display:${d.ap_edca ? "" : "none"}">
        ${edcaTable("ap_edca", d.ap_edca, meta)}
      </div>
    </details>

    <details class="sub" data-section="traffic"><summary>트래픽</summary>${trafficSection(d, meta)}</details>
    <details class="sub" data-section="flows"><summary>플로우 (flows / vo_flows / downlink)</summary>
      ${flowsSection(d, meta)}
    </details>`;
  div.querySelector('[data-path="agile_mode"]').value = d.agile_mode || "off";
  // 펼침을 되살린다. 절 이름은 위 템플릿의 data-section 한 곳에만 적는다 —
  // 두 곳에 적으면 한쪽만 바뀌었을 때 그 절이 다시 그릴 때마다 조용히 접힌다.
  div.querySelectorAll("details.sub[data-section]").forEach((el) => {
    el.open = isSectionOpen(i, el.dataset.section);
  });
  return div;
}

function renderBssList() {
  const host = $("bssList");
  // 카드를 통째로 다시 만든다 — 폼 열의 스크롤 위치와 초점을 먼저 적어 둔다.
  const scroller = formScroller();
  const scrollTop = scroller ? scroller.scrollTop : 0;
  const focus = focusMark(host);
  host.innerHTML = "";
  state.bss.forEach((d, i) => host.appendChild(bssRow(i, d)));
  host.querySelectorAll("details.sub[data-section]").forEach((el) =>
    el.addEventListener("toggle", () => {
      // 이미 떼어낸 옛 카드의 늦은 toggle(한 틱에 두 번 그린 경우)은 무시한다.
      if (!el.isConnected) return;
      const card = el.closest("[data-bss]");
      setSectionOpen(Number(card.dataset.bss), el.dataset.section, el.open);
    }));
  host.querySelectorAll("input,select").forEach((el) =>
    el.addEventListener("change", (ev) => {
      const path = ev.target.dataset.path || "";
      // 플로우 **종류**가 바뀌면 필드 자체가 달라진다 — 그 줄을 새 종류의
      // 기본값으로 다시 만든다. 남은 값을 끌고 가면 dither 기본값처럼
      // 종류마다 다른 것이 조용히 틀린 값으로 남는다 (CbrFlow off / ULL on).
      if (ev.target.dataset.structural && path.endsWith(".kind")) {
        const card = ev.target.closest("[data-bss]");
        const bss = state.bss[Number(card.dataset.bss)];
        const [list, idx] = path.split(".");
        const old = (bss[list] || [])[Number(idx)] || {};
        bss[list][Number(idx)] = defaultFlow(ev.target.value, old.ac);
        setSectionOpen(Number(card.dataset.bss), "flows", true);
        renderBssList(); schedulePreview();
        return;
      }
      readBssList();
      if (path === "__ap_edca_on") {
        // 토글은 ap_edca 절 안에 있다 — 켜자마자 나타난 표가 접혀 숨으면 안 된다.
        const card = ev.target.closest("[data-bss]");
        setSectionOpen(Number(card.dataset.bss), "ap_edca", true);
        renderBssList();
      }
      schedulePreview();
    }));
  host.querySelectorAll("[data-add-flow]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const card = btn.closest("[data-bss]");
      const bss = state.bss[Number(card.dataset.bss)];
      const name = btn.dataset.addFlow;
      bss[name] = (bss[name] || []).concat([defaultFlow("cbr", "VO")]);
      // 방금 더한 줄이 보여야 한다. 버튼이 절 안에 있으니 이미 열려 있지만,
      // 다른 곳에서 부르게 되어도 되돌아가지 않게 명시한다.
      setSectionOpen(Number(card.dataset.bss), "flows", true);
      renderBssList(); schedulePreview();
    }));
  host.querySelectorAll("[data-drop-flow]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const card = btn.closest("[data-bss]");
      const bss = state.bss[Number(card.dataset.bss)];
      const [name, idx] = btn.dataset.dropFlow.split(".");
      bss[name] = (bss[name] || []).filter((_, i) => i !== Number(idx));
      setSectionOpen(Number(card.dataset.bss), "flows", true);
      renderBssList(); schedulePreview();
    }));
  restoreFocus(host, focus);
  if (scroller) scroller.scrollTop = scrollTop;
}

/** AC별 테이블은 네 AC 전부여야 한다 — 한 칸만 고쳐도 나머지를 기본값으로 채운다. */
function completeAcTables(edca) {
  if (!edca) return;
  ["aifsn", "cwmin", "cwmax"].forEach((name) => {
    const table = edca[name];
    if (!table || Object.keys(table).length === 0) { delete edca[name]; return; }
    state.form.ac_list.forEach((ac) => {
      if (table[ac] === undefined) table[ac] = state.form.edca_defaults[name][ac];
    });
  });
  // lo/hi 둘 다 빈 AC는 무작위화를 안 쓴 것이다. 한쪽만 채운 경우는 남겨 둔다 —
  // 조용히 지우면 사용자가 "넣었는데 안 먹는다"를 보게 된다 (config가 말해 준다).
  const spans = edca.txop_limit_random;
  if (spans) {
    Object.keys(spans).forEach((ac) => {
      const s = spans[ac] || {};
      if (s.lo === undefined && s.hi === undefined) delete spans[ac];
    });
    if (Object.keys(spans).length === 0) delete edca.txop_limit_random;
  }
}

function readBssList() {
  const cards = Array.from($("bssList").children);
  state.bss = cards.map((card, i) => {
    // 구조(플로우 목록·ap_edca 유무)는 state에 있고, 값만 DOM에서 읽는다.
    const out = JSON.parse(JSON.stringify(state.bss[i] || {}));
    const apOn = card.querySelector('[data-path="__ap_edca_on"]');
    // 값 칸을 먼저 비운다 — 빈 칸이 '키 없음'이 되려면 지워져야 한다.
    card.querySelectorAll("[data-path]").forEach((el) => {
      const path = el.dataset.path;
      if (path.startsWith("__")) return;
      if (el.type === "checkbox") { setPath(out, path, el.checked); return; }
      if (el.tagName === "SELECT") { setPath(out, path, el.value); return; }
      if (el.value === "") { delPath(out, path); return; }
      setPath(out, path, el.type === "number" ? Number(el.value) : el.value);
    });
    ["edca.block_ack_acs", "ap_edca.block_ack_acs",
     "traffic.full_buffer_acs", "traffic.downlink_full_buffer_acs"].forEach((p) => {
      const boxes = card.querySelectorAll(`[data-set="${p}"]`);
      if (!boxes.length) return;
      setPath(out, p, Array.from(boxes).filter((b) => b.checked).map((b) => b.value));
    });
    completeAcTables(out.edca);
    completeAcTables(out.ap_edca);
    pruneEmpty(out);
    // `ap_edca`는 **마지막에** 정한다. 토글이 꺼져 있으면 폼에 값이 남아 있어도
    // null을 보내야 하고(= AP가 bss.edca를 쓴다), 켜져 있으면 빈 객체라도 보내야
    // 한다(= AP가 EdcaConfig 기본값을 쓴다). 둘은 다른 실행이다.
    if (apOn) out.ap_edca = apOn.checked ? (out.ap_edca || {}) : null;
    return out;
  });
  return state.bss;
}

function compatFlags() {
  const out = {};
  (state.form ? state.form.compat_flags : []).forEach((f) => {
    const el = $(`compat_${f.name}`);
    if (el && el.checked) out[f.name] = true;
  });
  return out;
}

function buildSpec() {
  readBssList();
  const spec = {
    sim_time: Math.max(1, Math.round(Number($("sim_time_ms").value) * 1000)),
    seed: $("seed").value === "" ? null : Number($("seed").value),
    phy_model: $("phy_model").value,
    rts_cts: $("rts_cts").checked,
    strict_standard: $("strict_standard").checked,
    phy: Object.assign(
      { mcs: Number($("mcs").value), bandwidth_mhz: 80, spatial_streams: 2 },
      compatFlags()),
    topology: Object.assign({
      layout: $("layout").value,
      columns: Number($("columns").value),
      ap_spacing_m: Number($("ap_spacing_m").value),
      walls_between_bss: $("walls_between_bss").checked,
      path_loss: $("path_loss").value,
      shadowing_sigma_db: Number($("shadowing_sigma_db").value),
    }, state.topologyExtra || {}),
    trace: {
      frames: $("trace_frames").checked,
      receptions: $("trace_frames").checked,
      // 명세가 상한을 지정했으면 그대로 둔다 (프리셋의 null = 상한 없음).
      // 폼이 조용히 상한을 끼워 넣으면 긴 실행의 기록이 잘린다.
      max_frames: state.traceMaxFrames === undefined ? 200000 : state.traceMaxFrames,
    },
    bss: state.bss,
  };
  // 프리셋에서 온 명세면 출처를 그대로 들고 간다 (결과 패널의 대조표가 이걸 본다).
  // 폼을 고쳐도 표시는 남는다 — 무엇을 재현하려던 실행인지가 기록이다.
  if (state.scenario) spec.scenario = state.scenario;
  if (state.phyExtra) Object.assign(spec.phy, state.phyExtra);
  if (state.timing) spec.timing = state.timing;
  return spec;
}

function applySpec(spec) {
  if (spec.phy_model) $("phy_model").value = spec.phy_model;
  if (spec.seed !== undefined) $("seed").value = spec.seed ?? "";
  if (spec.sim_time) $("sim_time_ms").value = spec.sim_time / 1000;
  if (spec.phy && spec.phy.mcs !== undefined) $("mcs").value = spec.phy.mcs;
  if (spec.rts_cts !== undefined) $("rts_cts").checked = spec.rts_cts;
  $("strict_standard").checked = !!spec.strict_standard;
  if (spec.trace) $("trace_frames").checked = !!spec.trace.frames;
  (state.form ? state.form.compat_flags : []).forEach((f) => {
    const el = $(`compat_${f.name}`);
    if (el) el.checked = !!(spec.phy && spec.phy[f.name]);
  });
  // 폼에 칸이 없는 PHY·타이밍 값(대역폭·SIFS 등)은 **명세에 그대로 남긴다** —
  // 프리셋이 20 MHz나 SIFS 16 µs를 준 것을 폼이 조용히 되돌리면 재현이 깨진다.
  state.phyExtra = {};
  Object.entries(spec.phy || {}).forEach(([k, v]) => {
    if (k !== "mcs" && !(state.form || { compat_flags: [] }).compat_flags
        .some((f) => f.name === k)) state.phyExtra[k] = v;
  });
  state.timing = spec.timing && Object.keys(spec.timing).length ? spec.timing : null;
  state.traceMaxFrames = spec.trace ? spec.trace.max_frames : undefined;
  const t = spec.topology || {};
  // 폼에 칸이 없는 topology 키(freq_ghz 등)도 명세에 남긴다 — phyExtra와 같은 이유.
  state.topologyExtra = {};
  Object.entries(t).forEach(([k, v]) => {
    if (!["layout", "columns", "ap_spacing_m", "walls_between_bss", "path_loss",
          "shadowing_sigma_db"].includes(k)) state.topologyExtra[k] = v;
  });
  if (t.layout) $("layout").value = t.layout;
  if (t.columns) $("columns").value = t.columns;
  if (t.ap_spacing_m !== undefined) $("ap_spacing_m").value = t.ap_spacing_m;
  $("walls_between_bss").checked = !!t.walls_between_bss;
  if (t.path_loss) $("path_loss").value = t.path_loss;
  $("shadowing_sigma_db").value = t.shadowing_sigma_db ?? 0;
  state.scenario = spec.scenario || null;
  if (spec.bss) {
    // 새 명세(기본값·프리셋·시나리오)는 새 시나리오다 — 펼친 절 없이 접힌 채로 시작한다.
    state.openSections.clear();
    state.bss = JSON.parse(JSON.stringify(spec.bss));
    renderBssList();
  }
  renderScenarioState();
}

function viewOptions() {
  return {
    show_cell_radius: $("pv_show_cell_radius").checked,
    show_walls: $("pv_show_walls").checked,
    show_hidden: $("pv_show_hidden").checked,
    show_asymmetric: $("pv_show_asymmetric").checked,
    show_below_mcs: $("pv_show_below_mcs").checked,
    show_labels: $("pv_show_labels").checked,
    show_grid: $("pv_show_grid").checked,
    rings: $("pv_rings").value,
    lang: $("pv_lang").value,
    selected: state.selected,
  };
}

/* ---------------------------------------------------------------- 통신 */
async function api(path, opts) {
  const res = await fetch(path, opts);
  const text = await res.text();
  let data;
  try { data = text ? JSON.parse(text) : {}; } catch (e) { data = { error: text }; }
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}
const postJSON = (path, body) =>
  api(path, { method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify(body) });

/* ------------------------------------------------------------ 배치 뷰 */
let previewTimer = null;
function schedulePreview() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(refreshPreview, 120);   // 슬라이더를 끌 때 폭주 방지
}

async function refreshPreview() {
  let data;
  try {
    data = await postJSON("/api/preview", { spec: buildSpec(), options: viewOptions() });
  } catch (e) {
    $("placementWarnings").innerHTML = `<div class="warn">설정 오류: ${escapeHtml(e.message)}</div>`;
    return;
  }
  state.lastPreview = data;
  $("seedLabel").textContent = `seed ${data.seed}`;
  $("placementFigure").innerHTML = data.svg;
  wireNodeClicks();
  renderWarnings("placementWarnings", data.warnings, data.figure_notes);
  renderSensing(data);
  renderLinkBudget(data);
  renderSelected(data);
}

function wireNodeClicks() {
  $("placementFigure").querySelectorAll("[data-node]").forEach((el) => {
    el.addEventListener("click", () => {
      const id = Number(el.dataset.node);
      state.selected = state.selected === id ? null : id;
      refreshPreview();
    });
  });
}

function renderWarnings(hostId, warnings, notes) {
  const host = $(hostId);
  host.innerHTML = "";
  (warnings || []).forEach((w) => {
    const d = document.createElement("div");
    d.className = "warn"; d.textContent = w; host.appendChild(d);
  });
  (notes || []).forEach((n) => {
    const d = document.createElement("div");
    d.className = "note"; d.textContent = n; host.appendChild(d);
  });
}

function renderSensing(data) {
  const host = $("sensingSummary");
  if (!data.topology) {
    host.innerHTML = `<div class="note">phy_model=ideal 에는 기하 배치가 없다.
      전원 상호 가청이고, 히든 노드는 <span class="chip">num_hidden</span>으로 수동 지정한다.</div>`;
    return;
  }
  const s = data.topology.sensing_summary;
  const rel = data.topology.relations;
  host.innerHTML = `
    <div class="metric-grid">
      ${metric("노드", s.nodes)}
      ${metric("히든 쌍", s.hidden_pairs, "같은 AP에 닿으면서 서로를 못 듣는 STA 쌍")}
      ${metric("비대칭 쌍", s.asymmetric_pairs, "한쪽만 들리는 쌍. 대칭 그래프로는 표현 못 하던 관계")}
      ${metric("미감지 링크", pct(s.unheard_fraction), "CCA-PD 미만 — 서로의 존재를 모른다")}
      ${metric("PD-only", pct(s.pd_only_fraction), "프리앰블은 잡히지만 ED 임계값 미만")}
      ${metric("ED 이상", pct(s.ed_fraction))}
      ${metric("수신전력 중앙값", s.rx_power_median_dbm.toFixed(1) + " dBm")}
    </div>
    ${rel.hidden_pairs.length ? `<p class="small">히든 쌍: ${
      rel.hidden_pairs.map((p) => `<span class="chip bad">${p[0]}↔${p[1]}</span>`).join(" ")}</p>` : ""}`;
}

function renderLinkBudget(data) {
  const host = $("linkBudget");
  if (!data.topology) { host.innerHTML = ""; return; }
  const lb = data.topology.link_budget;
  const links = data.topology.sta_links;
  const bad = links.filter((l) => l.below_configured_mcs);
  host.innerHTML = `
    <div class="metric-grid">
      ${metric("설정 MCS", lb.mcs_configured)}
      ${metric("요구 SNR", lb.required_snr_db + " dB")}
      ${metric("최악 링크 SNR", lb.worst_link_snr_db + " dB")}
      ${metric("지원 최고 MCS", lb.weakest_supported_mcs ?? "—", "가장 나쁜 링크가 감당하는 MCS")}
      ${metric("미달 링크", `${lb.links_below_configured_mcs}/${lb.links}`,
        "simple에서는 결과에 영향 없음(정보). precise에서는 그 STA들이 데이터를 못 보내면서 매체를 점유한다")}
    </div>
    ${bad.length ? `<p class="small">미달 STA: ${bad.map((l) =>
      `<span class="chip bad">${l.sta_id} (${l.snr_db} dB)</span>`).join(" ")}</p>` : ""}
    <details style="margin-top:6px"><summary class="small">STA별 링크 보기</summary>
      ${table(["STA", "BSS", "거리 m", "상향 dBm", "하향 dBm", "SNR dB", "지원 MCS"],
        links.map((l) => [l.sta_id, l.bss_id, l.distance_m, l.up_rx_dbm, l.down_rx_dbm,
                          l.snr_db, l.supported_mcs ?? "—"]),
        links.map((l) => l.below_configured_mcs))}
    </details>`;
}

function renderSelected(data) {
  const card = $("selectedCard");
  if (state.selected === null || !data.topology) { card.style.display = "none"; return; }
  card.style.display = "";
  const nodes = data.topology.nodes;
  const n = nodes.find((x) => x.node_id === state.selected);
  if (!n) { card.style.display = "none"; return; }
  const rel = data.topology.relations;
  const asym = rel.asymmetric_pairs.filter(
    (p) => p.listener === n.node_id || p.talker === n.node_id);
  const link = (data.topology.sta_links || []).find((l) => l.sta_id === n.node_id);
  $("selectedInfo").innerHTML = `
    <div class="metric-grid">
      ${metric(n.is_ap ? "AP" : "STA", n.node_id)}
      ${metric("BSS", n.bss_id)}
      ${metric("좌표", `${n.x}, ${n.y} m`)}
      ${metric("송신", `${n.tx_power_dbm} dBm ${n.antenna_gain_dbi >= 0 ? "+" : ""}${n.antenna_gain_dbi} dBi`)}
      ${link ? metric("AP까지 SNR", link.snr_db + " dB") : ""}
    </div>
    ${asym.length ? `<p class="small">비대칭 관계: ${asym.map((p) =>
      `<span class="chip bad">${p.talker} → ${p.listener}</span>`).join(" ")}
      <br>화살표 방향이 <em>들리는</em> 방향이다.</p>`
      : `<p class="small">이 노드가 얽힌 비대칭 센싱은 없다.</p>`}`;
}

/* ------------------------------------------------------ 시나리오 프리셋 */
function renderScenarioPresets() {
  const host = $("scenarioPresets");
  host.innerHTML = "";
  state.scenarioPresets.forEach((p) => {
    const b = document.createElement("button");
    b.className = "preset"; b.textContent = p.name;
    b.addEventListener("click", () => {
      state.activeScenario = p.id;
      state.scenarioParams = {};
      p.params.forEach((q) => { state.scenarioParams[q.name] = q.default; });
      renderScenarioParams();
    });
    host.appendChild(b);
  });
}

function renderScenarioParams() {
  const preset = state.scenarioPresets.find((p) => p.id === state.activeScenario);
  const host = $("scenarioParams");
  if (!preset) { host.innerHTML = ""; $("scenarioApplyRow").style.display = "none"; return; }
  $("scenarioWhy").innerHTML = `${escapeHtml(preset.doc)} — ${escapeHtml(preset.why)}`;
  $("scenarioApplyRow").style.display = "";
  host.innerHTML = preset.params.map((q) => {
    const value = state.scenarioParams[q.name];
    if (q.type === "bool") {
      return `<label class="inline"><input type="checkbox" data-sp="${q.name}"
        ${value ? "checked" : ""}> ${escapeHtml(q.label)}</label>` +
        (q.note ? `<div class="small">${escapeHtml(q.note)}</div>` : "");
    }
    if (q.type === "choice") {
      let choices = q.choices;
      if (q.name === "rate_bps") {
        choices = preset.rate_axis[state.scenarioParams.scenario || "A"] || [];
      }
      const current = value === null || value === undefined ? choices[1] : value;
      return `<label>${escapeHtml(q.label)}</label>
        <select data-sp="${q.name}">${choices.map((c) => `<option value="${c}"
          ${String(c) === String(current) ? "selected" : ""}>${
            q.name === "rate_bps" ? (c / 1e6) + " Mbps" : c}</option>`).join("")}</select>` +
        (q.note ? `<div class="small">${escapeHtml(q.note)}</div>` : "");
    }
    return `<label>${escapeHtml(q.label)}</label>
      <input type="number" data-sp="${q.name}" value="${value ?? ""}">` +
      (q.note ? `<div class="small">${escapeHtml(q.note)}</div>` : "");
  }).join("");
  host.querySelectorAll("[data-sp]").forEach((el) =>
    el.addEventListener("change", () => {
      const name = el.dataset.sp;
      state.scenarioParams[name] = el.type === "checkbox" ? el.checked
        : el.type === "number" ? Number(el.value)
        : (isNaN(Number(el.value)) ? el.value : Number(el.value));
      if (name === "scenario") { state.scenarioParams.rate_bps = null; }
      renderScenarioParams();      // rate 축은 시나리오에 딸려 바뀐다
    }));
}

async function applyScenarioPreset() {
  try {
    const data = await postJSON("/api/scenario", {
      preset: state.activeScenario, params: state.scenarioParams,
    });
    await resetSession();
    applySpec(data.spec);
    state.scenario = data.scenario;
    state.reference = data.reference;
    renderScenarioState();
    refreshPreview();
    renderReference(data.reference, null);
  } catch (e) {
    $("scenarioState").innerHTML = `<div class="warn">${escapeHtml(e.message)}</div>`;
  }
}

function renderScenarioState() {
  const host = $("scenarioState");
  if (!state.scenario) { host.textContent = ""; return; }
  const p = state.scenario.params || {};
  host.innerHTML = `<span class="chip">${escapeHtml(state.scenario.preset)}</span> ` +
    Object.entries(p).map(([k, v]) => `${escapeHtml(k)}=${escapeHtml(v)}`).join(" · ") +
    `<br>폼을 고쳐도 이 표시는 남는다 — 무엇을 재현하려던 실행인지가 기록이다.`;
}

/* ------------------------------------------------------------ 세션 제어 */
async function ensureSession() {
  if (state.sessionId) return state.sessionId;
  const data = await postJSON("/api/session", { spec: buildSpec() });
  state.sessionId = data.session_id;
  state.simTimeUs = data.sim_time_us;
  state.apIds = data.ap_ids || [];
  setStatus(`세션 ${data.session_id} 시작 (seed ${data.seed})`);
  return state.sessionId;
}

async function control(action, extra) {
  const id = await ensureSession();
  const st = await postJSON(`/api/session/${id}/control`,
                            Object.assign({ action }, extra || {}));
  applyState(st);
  startPolling();
}

function applyState(st) {
  if (!st) return;
  const clock = st.clock_us || 0;
  const total = st.sim_time_us || state.simTimeUs || 1;
  $("progressBar").style.width = `${Math.min(100, (clock / total) * 100).toFixed(1)}%`;
  const flag = st.error ? "오류" : st.running ? "실행 중" : st.done ? "완료" : "정지";
  setStatus(`${flag} — ${(clock / 1000).toFixed(1)} / ${(total / 1000).toFixed(0)} ms` +
            (st.frames_recorded ? ` · 프레임 ${st.frames_recorded}` : "") +
            (st.trace_truncated ? " · 기록 잘림" : "") +
            (st.error ? ` · ${st.error}` : ""));
  $("btnPause").disabled = !st.running;
}

function setStatus(text) { $("statusLine").textContent = text; }

function startPolling() {
  if (state.polling) return;
  state.polling = setInterval(async () => {
    if (!state.sessionId) return;
    let st;
    try { st = await api(`/api/session/${state.sessionId}/state`); }
    catch (e) { stopPolling(); setStatus(`세션 없음: ${e.message}`); return; }
    applyState(st);
    if ($("tlFollow").checked && st.running) loadTimelineLatest(st.clock_us);
    if ($("resFollow").checked && st.running) loadResults();
    if (!st.running) {
      stopPolling();
      if ($("tlFollow").checked) loadTimelineLatest(st.clock_us);
      loadResults().catch(() => {});
    }
  }, 500);
}
function stopPolling() { clearInterval(state.polling); state.polling = null; }

async function resetSession() {
  stopPolling();
  if (state.sessionId) {
    try { await api(`/api/session/${state.sessionId}`, { method: "DELETE" }); } catch (e) {}
  }
  state.sessionId = null;
  $("progressBar").style.width = "0";
  setStatus("초기화됨");
  $("timelineFigure").innerHTML = `<div class="note">세션을 다시 시작하면 그려진다.</div>`;
}

/* -------------------------------------------------------------- 타임라인 */
async function loadTimeline(startMs, spanMs) {
  if (!state.sessionId) { setStatus("먼저 실행할 것"); return; }
  const start = Math.max(0, Math.round(startMs * 1000));
  const end = start + Math.max(100, Math.round(spanMs * 1000));
  const ap = state.apIds.map((a) => `ap=${a}`).join("&");
  const data = await api(
    `/api/session/${state.sessionId}/timeline?start_us=${start}&end_us=${end}&svg=1&lang=${$("pv_lang").value}&${ap}`);
  state.lastTimeline = Object.assign({ start_us: start, end_us: end }, data);
  $("timelineFigure").innerHTML = data.svg ||
    `<div class="note">이 구간에 기록이 없다.</div>`;
  const s = data.summary || {};
  $("tlSummary").textContent = data.trace_enabled
    ? `구간 프레임 ${data.frames.length}${data.clipped ? " (상한에서 잘림)" : ""} · ` +
      `전체 ${s.frames ?? "?"}건, 겹침 플래그 ${s.overlapped ?? "?"}건 ` +
      `(표시는 쌍의 합집합)` +
      (data.receptions_enabled ? "" : " · 수신 기록 꺼짐") +
      (data.truncated ? " · trace가 max_frames에서 잘렸다" : "")
    : "trace.frames가 꺼져 있다 — 좌측에서 켜고 다시 실행할 것";
}

function loadTimelineLatest(clockUs) {
  const span = Number($("tlSpan").value) || 5;
  const start = Math.max(0, (clockUs || 0) / 1000 - span);
  $("tlStart").value = start.toFixed(1);
  return loadTimeline(start, span);
}

/* ---------------------------------------------------------------- 결과 */
function renderReference(ref, kpi) {
  const card = $("kpiCard");
  if (!ref && !kpi) { card.style.display = "none"; return; }
  card.style.display = "";
  $("kpiDoc").textContent = ref ? `${ref.name || ""} · ${ref.doc || ""}` : "";
  let html = "";
  if (kpi) {
    html += `<h2 class="small">우리 관측 — ${escapeHtml(kpi.kpi_label || kpi.kpi)}</h2>`;
    if (kpi.error) {
      html += `<div class="warn">${escapeHtml(kpi.error)}</div>`;
    } else if (kpi.kpi === "worst_sta_p95") {
      html += `<div class="metric-grid">
        ${metric("최악 STA p95", fmtUs(kpi.worst_p95_us) + " µs")}
        ${metric("그 STA", kpi.worst_sta_id)}
        ${metric("대상 STA", (kpi.sta_ids || []).join(", "))}
      </div>` + table(["STA", "p95 µs", "성공"],
        Object.keys(kpi.per_sta_p95_us || {}).map((k) =>
          [k, fmtUs(kpi.per_sta_p95_us[k]), kpi.per_sta_success[k]]));
    } else {
      const p = kpi.percentiles_us || {};
      html += table(["표본", "평균 µs", "p90", "p95", "p99"],
        [[kpi.n, fmtUs(kpi.mean_us), fmtUs(p.p90), fmtUs(p.p95), fmtUs(p.p99)]]);
    }
    if (kpi.note) html += `<div class="small">${escapeHtml(kpi.note)}</div>`;
  }
  if (ref) {
    html += `<h2 class="small">원문 ${escapeHtml(ref.doc || "")}</h2>`;
    if (ref.error) {
      html += `<div class="warn">${escapeHtml(ref.error)}</div>`;
    } else {
      html += table(ref.columns.map((c) => c.label),
        ref.rows.map((r) => ref.columns.map((c) => {
          const v = r[c.key];
          return typeof v === "number" ? (c.key.endsWith("_pct")
            ? v.toFixed(2) : fmtUs(v)) : v;
        })),
        ref.rows.map((r) => !r.current));
    }
    if (ref.note) html += `<div class="small">${escapeHtml(ref.note)}</div>`;
  }
  $("kpiPanel").innerHTML = html;
}

function renderConfigSummary(summary) {
  const host = $("configSummary");
  if (!summary) { host.innerHTML = ""; return; }
  // **키를 하드코딩하지 않는다** — 시뮬레이터가 늘린 키(legacy_*·txop_limit_random·
  // ap_edca*·full_buffer_* 등)가 자동으로 여기 뜬다 (docs/PROMPT-gui.md 부록 3).
  const rows = Object.keys(summary).sort().map((k) => {
    const v = summary[k];
    const text = (v === null || v === undefined) ? "—"
      : typeof v === "object" ? JSON.stringify(v) : String(v);
    return [k, text];
  });
  host.innerHTML = table(["키", "값"], rows,
    rows.map(([k]) => k.startsWith("legacy_")));
}

async function loadResults() {
  if (!state.sessionId) return;
  const data = await api(
    `/api/session/${state.sessionId}/results?chart=1&mode=${$("resMode").value}&lang=${$("pv_lang").value}`);
  const r = data.results;
  state.lastResults = r;
  renderWarnings("resultWarnings", r.warnings, []);
  $("latencyChart").innerHTML = data.chart_svg || "";
  $("occupancyChart").innerHTML = data.occupancy_svg || "";
  state.lastOccupancy = data.occupancy || [];

  const rows = r.groups.map((g) => [
    g.label, g.n,
    fmtUs(g.mean_us), fmtUs(g.percentiles_us["90"]), fmtUs(g.percentiles_us["95"]),
    fmtUs(g.percentiles_us["99"]), fmtUs(g.percentiles_us["99.9"]),
  ]);
  $("latencyTable").innerHTML =
    table(["그룹", "성공", "평균", "p90", "p95", "p99", "p99.9"], rows) +
    `<p class="small">단위 µs. <strong>성공한 프레임만</strong> 센다 —
     폐기율 ${(r.drop_rate * 100).toFixed(2)} %와 함께 볼 것.
     P-EDCA의 주장은 꼬리(p99·p99.9)에 있다.</p>`;

  const n = r.metric_notes;
  $("mediumMetrics").innerHTML = [
    metric(n.medium_overlap_rate.label, r.medium_overlap_rate.toFixed(4), n.medium_overlap_rate.caveat),
    metric(n.rx_corruption_rate.label, r.rx_corruption_rate.toFixed(4), n.rx_corruption_rate.caveat),
    metric(n.drop_rate.label + " (VO)", pct(r.drop_rate), n.drop_rate.caveat),
    metric("폐기율 (BE)", pct(r.be_drop_rate)),
    metric(n.lifetime_dropped.label, r.lifetime_dropped, n.lifetime_dropped.caveat),
    metric(n.fairness.label, Number(r.fairness).toFixed(4), n.fairness.caveat),
    metric(n.ds_transmitted.label, r.ds_transmitted, n.ds_transmitted.caveat),
    metric("TXOP (P-EDCA / EDCA)", `${r.pedca_txops} / ${r.edca_txops}`),
    metric(n.ampdu_mpdus.label,
           r.ampdu.n ? `평균 ${r.ampdu.mean.toFixed(2)} / 최대 ${r.ampdu.max}` : "—",
           n.ampdu_mpdus.caveat),
    metric(n.txop_exchanges.label,
           r.txop_exchanges.n
             ? `평균 ${r.txop_exchanges.mean.toFixed(2)} / 최대 ${r.txop_exchanges.max}`
             : "—",
           n.txop_exchanges.caveat),
    metric("총 전송", r.total_transmissions),
  ].join("");

  const sta = r.per_sta.filter((s) => !s.is_ap);
  $("staTable").innerHTML = table(
    ["STA", "BSS", "역할", "성공", "폐기", "lifetime 폐기", "평균 µs",
     "내부충돌", "외부실패", "DS-CTS", "A-MPDU k"],
    sta.map((s) => [s.sta_id, s.bss_id,
      (s.pedca ? "P-EDCA" : s.vo ? "VO" : "BE") + (s.measured ? "" : " (비측정)"),
      s.success, s.dropped, s.lifetime_dropped,
      s.mean_us === null ? "—" : s.mean_us.toFixed(0),
      s.internal_collisions, s.external_failures, s.ds_transmitted,
      s.ampdu && s.ampdu.n ? `${s.ampdu.mean.toFixed(1)} (max ${s.ampdu.max})` : "—"]),
    sta.map((s) => s.dropped > 0));

  // AP 행은 따로 보여준다 — 다운링크를 켜면 AP가 경쟁자이고, 그 지연은 집계
  // 헬퍼에 들어가지 않는다 (GUIDE §5c).
  const aps = r.per_sta.filter((s) => s.is_ap);
  if (aps.some((s) => s.success || s.dropped)) {
    $("staTable").innerHTML += `<h2 class="small">AP (다운링크)</h2>` + table(
      ["AP", "BSS", "성공", "폐기", "평균 µs", "외부실패"],
      aps.map((s) => [s.sta_id, s.bss_id, s.success, s.dropped,
        s.mean_us === null ? "—" : s.mean_us.toFixed(0), s.external_failures])) +
      `<div class="small">AP의 지연은 <strong>집계 지표에 들어가지 않는다</strong>
       (vo_only 필터가 vo_enabled를 보고 AP는 False다).</div>`;
  }

  renderReference(r.reference, r.kpi);
  renderConfigSummary(r.config_summary);
}

/* ---------------------------------------------------------------- 내보내기 */
async function exportFigure(kind, format, body) {
  const res = await fetch(`/api/figure?format=${format}`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(Object.assign({ kind }, body)),
  });
  if (!res.ok) { const e = await res.json().catch(() => ({})); alert(e.error || "내보내기 실패"); return; }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = `${kind}.${format}`;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/* ---------------------------------------------------------------- 유틸 */
function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function metric(k, v, caveat) {
  return `<div class="metric"><div class="k">${escapeHtml(k)}</div>
    <div class="v">${escapeHtml(v)}</div>
    ${caveat ? `<div class="c">${escapeHtml(caveat)}</div>` : ""}</div>`;
}
function table(head, rows, flags) {
  return `<table><thead><tr>${head.map((h) => `<th class="num">${escapeHtml(h)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map((r, i) => `<tr class="${flags && flags[i] ? "dim" : ""}">${
      r.map((c) => `<td class="num">${escapeHtml(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
}
const pct = (v) => (v === null || v === undefined) ? "—" : (v * 100).toFixed(2) + " %";
const fmtUs = (v) => (v === null || v === undefined) ? "—" : Math.round(v).toLocaleString();

/* ---------------------------------------------------------------- 초기화 */
function renderCompatFlags() {
  const meta = state.form;
  $("compatFlags").innerHTML = meta.compat_flags.map((f) => `
    <label class="inline"><input type="checkbox" id="compat_${f.name}">
      ${escapeHtml(f.label)}</label>
    <div class="small">${escapeHtml(f.note)}</div>`).join("");
  $("compatNote").textContent = meta.compat_note;
  $("compatFlags").querySelectorAll("input").forEach((el) =>
    el.addEventListener("change", schedulePreview));
}

async function init() {
  const defaults = await api("/api/defaults");
  state.presets = defaults.presets;
  state.scenarioPresets = defaults.scenario_presets || [];
  state.form = defaults.form;
  state.defaultSpec = defaults.spec;
  $("rtsCtsNote").textContent = state.form.unwired.rts_cts;
  renderCompatFlags();
  renderScenarioPresets();

  const host = $("presets");
  defaults.presets.forEach((p) => {
    const b = document.createElement("button");
    b.className = "preset"; b.textContent = p.name;
    b.addEventListener("click", async () => {
      state.scenario = null;
      state.activeScenario = null;
      renderScenarioParams();
      applySpec(Object.assign({}, defaults.spec, p.spec));
      $("presetWhy").textContent = p.why;
      state.selected = null;
      await resetSession();
      refreshPreview();
    });
    host.appendChild(b);
  });
  applySpec(defaults.spec);

  document.querySelectorAll("aside input, aside select").forEach((el) => {
    if (el.dataset.sp || el.closest("#bssList")) return;   // 자기 핸들러가 있다
    el.addEventListener("change", schedulePreview);
  });
  document.querySelectorAll(".pv").forEach((el) =>
    el.addEventListener("change", refreshPreview));

  $("scenarioApply").onclick = applyScenarioPreset;
  $("scenarioClear").onclick = () => {
    state.scenario = null; state.activeScenario = null; state.reference = null;
    renderScenarioParams(); renderScenarioState(); renderReference(null, null);
  };

  $("addBss").onclick = () => {
    const last = state.bss[state.bss.length - 1] || {};
    state.bss.push(Object.assign(JSON.parse(JSON.stringify(last)), { measured: false }));
    if (state.bss.length > 1 && $("layout").value === "single") $("layout").value = "grid";
    renderBssList(); schedulePreview();
  };
  $("delBss").onclick = () => {
    if (state.bss.length <= 1) return;
    state.bss.pop();
    forgetSections(state.bss.length);   // 떼어낸 BSS의 펼침도 버린다 — 다시 더하면 접힌 채로
    if (state.bss.length === 1) $("layout").value = "single";
    renderBssList(); schedulePreview();
  };

  $("btnRun").onclick = () => control("run");
  $("btnPause").onclick = () => control("pause");
  $("btnStep").onclick = () => control("step", { step_us: 1000 });
  $("btnReset").onclick = resetSession;
  $("btnRunUntil").onclick = () => {
    const ms = Number($("untilMs").value);
    if (!ms) return;
    control("run", { until_us: Math.round(ms * 1000) });
  };
  $("btnClearSel").onclick = () => { state.selected = null; refreshPreview(); };
  $("btnSvg").onclick = () =>
    exportFigure("placement", "svg", { spec: buildSpec(), options: viewOptions() });
  $("btnPdf").onclick = () =>
    exportFigure("placement", "pdf", { spec: buildSpec(), options: viewOptions() });

  $("tlLoad").onclick = () => loadTimeline(Number($("tlStart").value), Number($("tlSpan").value));
  $("tlLatest").onclick = async () => {
    const st = state.sessionId ? await api(`/api/session/${state.sessionId}/state`) : null;
    loadTimelineLatest(st ? st.clock_us : 0);
  };
  $("tlPdf").onclick = () => {
    const t = state.lastTimeline;
    if (!t) { alert("먼저 구간을 불러올 것"); return; }
    exportFigure("timeline", "pdf", {
      frames: t.frames, receptions: t.receptions,
      start_us: t.start_us, end_us: t.end_us, ap_ids: state.apIds,
      receptions_enabled: t.receptions_enabled,
    });
  };
  $("resLoad").onclick = () => loadResults();
  $("resMode").onchange = () => loadResults();
  $("resPdf").onclick = () => {
    if (!state.lastResults) { alert("먼저 결과를 불러올 것"); return; }
    exportFigure("latency", "pdf", {
      curves: state.lastResults.curves, options: { mode: $("resMode").value },
    });
  };

  document.querySelectorAll(".tabs button").forEach((b) =>
    b.addEventListener("click", () => {
      document.querySelectorAll(".tabs button").forEach((x) => x.classList.remove("active"));
      document.querySelectorAll(".panel").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      $(`tab-${b.dataset.tab}`).classList.add("active");
    }));

  refreshPreview();
}

init().catch((e) => setStatus(`초기화 실패: ${e.message}`));

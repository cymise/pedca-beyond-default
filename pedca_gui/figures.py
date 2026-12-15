"""명세 -> 그림. 서버·테스트·내보내기가 전부 이 함수를 거친다.

배치 미리보기는 **시뮬레이션을 돌리지 않는다.** `Simulator.__init__`이 배치와
수신전력 행렬을 만들므로, 만들기만 하고 `run()`을 안 하면 된다. 40 노드에
1600칸이라 즉시 끝난다 — 그래서 AP 간격이나 셀 반경을 바꾸면 배치 뷰가 바로 갱신된다.

같은 명세는 같은 배치를 준다(난수 스트림이 seed의 함수다). 그래서 부모 프로세스가
그린 그림과 자식 프로세스가 돌리는 시뮬레이션의 배치가 일치한다 —
`tests/test_gui_figures.py::test_preview_matches_worker_topology`가 이를 고정한다.
"""

from __future__ import annotations

from dataclasses import dataclass

from pedca_sim import Simulator
from pedca_sim.config import PhyModel
from pedca_sim.sinr import required_snr_for_mcs
from pedca_sim.topology import TGaxEnterprise

from .labels import label
from .observables import link_budget_per_sta, node_table, sensing_relations
from .placement_view import PlacementInput, PlacementOptions, render_placement
from .scenario import build_config, cell_radii, normalise_spec, standard_warnings

__all__ = ["Preview", "build_preview", "placement_figure", "preview_payload"]


@dataclass
class Preview:
    """돌리기 전에 알 수 있는 것 전부."""

    spec: dict
    cfg: object
    sim: Simulator
    warnings: list[str]

    @property
    def topo(self):
        return self.sim.topology


def build_preview(spec: dict | None) -> Preview:
    spec = normalise_spec(spec)
    cfg = build_config(spec)
    sim = Simulator(cfg)     # 배치만 만들고 돌리지 않는다
    return Preview(spec=spec, cfg=cfg, sim=sim, warnings=standard_warnings(cfg))


def _placement_input(pv: Preview) -> PlacementInput:
    cfg = pv.cfg
    noise = cfg.phy.noise_floor_dbm()
    margin = cfg.phy.implementation_margin_db
    data_threshold = noise + required_snr_for_mcs(cfg.phy.mcs) + margin
    return PlacementInput(
        topo=pv.topo,
        cell_radii=cell_radii(pv.spec),
        cca_pd_dbm=cfg.phy.cca_pd(),
        cca_ed_dbm=cfg.phy.cca_ed_dbm,
        data_threshold_dbm=data_threshold,
        mcs=cfg.phy.mcs,
        freq_ghz=cfg.topology.freq_ghz,
        path_loss=cfg.topology.path_loss or TGaxEnterprise(),
        sta_links=link_budget_per_sta(
            pv.topo, mcs=cfg.phy.mcs, noise_dbm=noise, margin_db=margin
        ),
    )


def _default_subtitle(pv: Preview, lang: str) -> str:
    cfg = pv.cfg
    t = pv.spec["topology"]
    bits = [
        f"{len(cfg.bss)} BSS",
        f"{sum(b.num_sta for b in cfg.bss)} STA",
        f"phy={cfg.phy_model.value}",
        f"MCS {cfg.phy.mcs} / {cfg.phy.bandwidth_mhz} MHz",
        f"CCA-PD {cfg.phy.cca_pd():.0f} dBm",
    ]
    if len(cfg.bss) > 1:
        bits.insert(2, f"AP spacing {float(t.get('ap_spacing_m', 0)):g} m")
    if cfg.topology.shadowing_sigma_db:
        bits.append(f"shadowing sigma={cfg.topology.shadowing_sigma_db:g} dB")
    bits.append(f"seed {pv.sim.streams.master}")
    return "  |  ".join(bits)


def placement_figure(pv: Preview, opt: PlacementOptions | None = None):
    """배치 그림. `phy_model=ideal`이면 이유를 적은 빈 그림이 나온다."""
    opt = opt or PlacementOptions()
    if pv.cfg.phy_model is PhyModel.IDEAL or pv.topo is None:
        from .placement_view import empty_placement

        return empty_placement(opt)
    if opt.subtitle is None:
        opt.subtitle = _default_subtitle(pv, opt.lang)
    if opt.title is None:
        opt.title = "BSS 배치" if opt.lang == "ko" else "BSS placement"
    fig = render_placement(_placement_input(pv), opt)
    if pv.cfg.topology.shadowing_sigma_db:
        fig.notes.append(
            "shadowing이 켜져 있다 — 배치가 통제 변수가 아니다. "
            "배치 seed를 여러 개 돌려 평균낼 것 (docs/GUIDE.md 5절)"
        )
    return fig


def preview_payload(pv: Preview) -> dict:
    """브라우저가 표로 그릴 값들. 그림과 같은 계산을 쓴다."""
    cfg = pv.cfg
    out: dict = {
        "warnings": list(pv.warnings),
        # 프리셋에서 온 명세면 출처가 붙어 있다 (reference.py) — 결과 패널이
        # 원문 대조표를 그릴지 여기서 알 수 있다.
        "scenario": pv.spec.get("scenario"),
        "seed": pv.sim.streams.master,
        "phy_model": cfg.phy_model.value,
        "cca_pd_dbm": round(cfg.phy.cca_pd(), 2),
        "cca_ed_dbm": cfg.phy.cca_ed_dbm,
        "noise_floor_dbm": round(cfg.phy.noise_floor_dbm(), 2),
        "sim_time_us": cfg.sim_time,
        "bss": [
            {
                "bss_id": b.bss_id, "num_sta": b.num_sta, "num_vo": b.num_vo,
                "num_pedca": b.num_pedca, "measured": b.measured,
                "pedca_enabled": b.pedca.enabled, "agile_mode": b.agile_mode.value,
                "aifsn": dict(b.edca.aifsn), "pedca_aifsn": b.pedca.aifsn,
            }
            for b in cfg.bss
        ],
    }
    if pv.topo is None:
        out["topology"] = None
        out["notes"] = [label("no_topology", "ko")]
        return out

    pd = cfg.phy.cca_pd()
    links = link_budget_per_sta(
        pv.topo, mcs=cfg.phy.mcs, noise_dbm=cfg.phy.noise_floor_dbm(),
        margin_db=cfg.phy.implementation_margin_db,
    )
    out["topology"] = {
        "nodes": node_table(pv.topo),
        "sensing_summary": pv.topo.sensing_summary(pd, cfg.phy.cca_ed_dbm),
        "relations": sensing_relations(pv.topo, pd),
        "link_budget": pv.topo.link_budget(
            cfg.phy.mcs, cfg.phy.noise_floor_dbm(), cfg.phy.implementation_margin_db
        ),
        "sta_links": [l.as_dict() for l in links],
    }
    return out

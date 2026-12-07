"""Program-writing API for the DSL v0 (T3).

A program builds one :class:`~p2s.dsl.spec.AssetSpec`.  Primitives are added as
separate solids in a link; solids may overlap and are never boolean-merged
(plan T3 step 2).  This module is standard-library only: Blender's Python
imports it directly.

Example (tests/fixtures/positive/drawer_cabinet/program.py)::

    from p2s.dsl import Program

    W, D, H = 0.40, 0.35, 0.60
    p = Program("drawer_cabinet")
    body = p.link("body", material="wood")
    body.box(size=(W, D, H), center=(0, 0, H / 2))
    drawer = p.link("drawer", material="wood")
    drawer.box(size=(W - 0.02, D - 0.03, 0.15), center=(0, -0.02, 0.42))
    p.joint("drawer_slide", parent="body", child="drawer",
            type="prismatic", axis=(0, -1, 0), origin=(0, 0, 0.42),
            limits=(0.0, 0.25), q0=0.0)
    p.build()
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator, Mapping, Sequence

from p2s.dsl.spec import AssetSpec, Joint, Link, Mimic, Pose, Solid

#: When set, `Program.param` returns the supplied value (a differentiable
#: scalar tensor during fitting) instead of the declared initial scalar.
ACTIVE_VALUES: ContextVar[Mapping[str, Any] | None] = ContextVar(
    "p2s_active_param_values", default=None)


@contextmanager
def parameter_values(values: Mapping[str, Any] | None) -> Iterator[None]:
    token = ACTIVE_VALUES.set(values)
    try:
        yield
    finally:
        ACTIVE_VALUES.reset(token)


class LinkBuilder:
    """Adds solids to one link.  All methods return ``self`` for chaining."""

    def __init__(self, program: "Program", link: Link):
        self._program = program
        self._link = link

    # -- generic ---------------------------------------------------------
    def solid(self, primitive: str, params: dict[str, Any],
              center: Sequence[float] = (0.0, 0.0, 0.0),
              rpy: Sequence[float] = (0.0, 0.0, 0.0),
              material: str | None = None) -> "LinkBuilder":
        self._link.solids.append(Solid(
            primitive=primitive, params=dict(params),
            pose=Pose(tuple(center), tuple(rpy)),
            material=material if material is not None else self._link.material,
        ))
        return self

    # -- primitives ------------------------------------------------------
    def box(self, size: Sequence[float], center: Sequence[float] = (0, 0, 0),
            rpy: Sequence[float] = (0, 0, 0), material: str | None = None) -> "LinkBuilder":
        return self.solid("box", {"size": tuple(size)}, center, rpy, material)

    def rounded_box(self, size: Sequence[float], radius: float,
                    center: Sequence[float] = (0, 0, 0),
                    rpy: Sequence[float] = (0, 0, 0),
                    material: str | None = None) -> "LinkBuilder":
        return self.solid("rounded_box", {"size": tuple(size), "radius": radius},
                          center, rpy, material)

    def cylinder(self, radius: float, height: float,
                 center: Sequence[float] = (0, 0, 0),
                 rpy: Sequence[float] = (0, 0, 0),
                 material: str | None = None) -> "LinkBuilder":
        return self.solid("cylinder", {"radius": radius, "height": height},
                          center, rpy, material)

    def sphere(self, radius: float, center: Sequence[float] = (0, 0, 0),
               material: str | None = None) -> "LinkBuilder":
        return self.solid("sphere", {"radius": radius}, center, material=material)

    def extrude(self, profile: Sequence[Sequence[float]], height: float,
                center: Sequence[float] = (0, 0, 0),
                rpy: Sequence[float] = (0, 0, 0),
                holes: Sequence[Sequence[Sequence[float]]] | None = None,
                cap: bool = True, material: str | None = None) -> "LinkBuilder":
        """Extrude an XY polygon (CCW outer boundary) along +Z."""
        return self.solid("extrude",
                          {"profile": [list(p) for p in profile],
                           "holes": [[list(p) for p in h] for h in (holes or [])],
                           "height": height, "cap": cap},
                          center, rpy, material)

    def revolve(self, profile: Sequence[Sequence[float]],
                center: Sequence[float] = (0, 0, 0),
                rpy: Sequence[float] = (0, 0, 0),
                angle_deg: float = 360.0,
                material: str | None = None) -> "LinkBuilder":
        """Revolve an (r, z) profile around +Z."""
        return self.solid("revolve",
                          {"profile": [list(p) for p in profile], "angle_deg": angle_deg},
                          center, rpy, material)

    def loft(self, profiles: Sequence[Sequence[Sequence[float]]],
             z_positions: Sequence[float] | None = None,
             center: Sequence[float] = (0, 0, 0),
             rpy: Sequence[float] = (0, 0, 0),
             material: str | None = None) -> "LinkBuilder":
        """Loft between equal-vertex-count XY polygons at increasing z."""
        params: dict[str, Any] = {"profiles": [[list(p) for p in sec] for sec in profiles]}
        if z_positions is not None:
            params["z_positions"] = list(z_positions)
        return self.solid("loft", params, center, rpy, material)

    def tube(self, path: Sequence[Sequence[float]], radius: float,
             segments: int = 24, closed: bool = False,
             center: Sequence[float] = (0, 0, 0),
             rpy: Sequence[float] = (0, 0, 0),
             material: str | None = None) -> "LinkBuilder":
        return self.solid("tube",
                          {"path": [list(p) for p in path], "radius": radius,
                           "segments": segments, "closed": closed},
                          center, rpy, material)

    def mesh_file(self, path: str, center: Sequence[float] = (0, 0, 0),
                  rpy: Sequence[float] = (0, 0, 0),
                  material: str | None = None) -> "LinkBuilder":
        return self.solid("mesh_file", {"path": path}, center, rpy, material)


class Program:
    """Builds one :class:`AssetSpec`."""

    def __init__(self, asset_id: str):
        self._spec = AssetSpec(asset_id=asset_id)
        self._built = False

    # -- structure -------------------------------------------------------
    def link(self, name: str, material: str | None = None) -> LinkBuilder:
        link = Link(name=name, material=material)
        if any(existing.name == name for existing in self._spec.links):
            raise ValueError(f"duplicate link {name!r}")
        self._spec.links.append(link)
        return LinkBuilder(self, link)

    def joint(self, name: str, parent: str, child: str, type: str,
              axis: Sequence[float] = (1.0, 0.0, 0.0),
              origin: Sequence[float] = (0.0, 0.0, 0.0),
              rpy: Sequence[float] = (0.0, 0.0, 0.0),
              limits: Sequence[float] | None = None,
              q0: float = 0.0,
              mimic: Mimic | None = None,
              mimic_joint: str | None = None,
              mimic_multiplier: float = 1.0,
              mimic_offset: float = 0.0,
              contact_exempt: Sequence[dict[str, str]] | None = None) -> Joint:
        if mimic is not None and mimic_joint is not None:
            raise ValueError("pass either mimic or mimic_joint, not both")
        if mimic is None and mimic_joint is not None:
            mimic = Mimic(joint=mimic_joint, multiplier=mimic_multiplier,
                          offset=mimic_offset)
        joint = Joint(
            name=name, type=type, parent=parent, child=child,
            origin_xyz=tuple(origin), origin_rpy=tuple(rpy), axis=tuple(axis),
            limits=tuple(limits) if limits is not None else None,
            q0=q0, mimic=mimic,
            contact_exempt=[dict(x) for x in (contact_exempt or [])],
        )
        if any(existing.name == name for existing in self._spec.joints):
            raise ValueError(f"duplicate joint {name!r}")
        self._spec.joints.append(joint)
        return joint

    # -- metadata --------------------------------------------------------
    def param(self, name: str, value: Any, bounds: Sequence[float] | None = None,
              source: str = "measured", note: str = "") -> Any:
        """Declare a fitted constant and return its value for this execution.

        Without an active parameter context the declared initial value is
        returned (numeric programs, Blender materialization).  During a tensor
        evaluation the context supplies a differentiable scalar instead.
        `bounds` is the optional search interval; P7 derives one when absent.
        """
        meta: dict[str, Any] = {"value": value, "source": source, "note": note}
        if bounds is not None:
            meta["bounds"] = tuple(float(b) for b in bounds)
        self._spec.params[name] = meta
        active = ACTIVE_VALUES.get()
        if active is not None and name in active:
            return active[name]
        return value

    def material(self, name: str, **properties: Any) -> "Program":
        self._spec.materials[name] = dict(properties)
        return self

    def scene(self, floor_tilt_deg: float = 0.0, **options: Any) -> "Program":
        self._spec.scene.update({"floor_tilt_deg": floor_tilt_deg, **options})
        return self

    def physics_override(self, value: dict[str, Any]) -> "Program":
        self._spec.physics_override = dict(value)
        return self

    # -- finalize --------------------------------------------------------
    @property
    def spec(self) -> AssetSpec:
        return self._spec

    def build(self) -> AssetSpec:
        """Validate and finalize the spec.  Mesh generation happens in
        ``blender_impl`` (Blender side) or the exporter (host side)."""
        if not self._built:
            self._spec.validate()
            self._built = True
        return self._spec

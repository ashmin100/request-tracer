"""uv.lock 을 직접 읽어 패키지 노드와 의존 간선으로 만든다.

uv.lock 형식은 안정성이 보장되지 않는다. 형식이 바뀌어 간선이 틀어지면
tests/test_acceptance_deepcowork.py 의 uv workspace metadata 대조 테스트가 잡는다.
"""
import tomllib
from collections import defaultdict, deque
from dataclasses import dataclass, field

from packaging.markers import Marker

# 배포 대상(리눅스 x86_64, CPython 3.11). 플랫폼 조건(marker)을 이 환경으로 평가한다.
LINUX_X86_64 = {
    "sys_platform": "linux", "platform_system": "Linux", "os_name": "posix",
    "platform_machine": "x86_64", "implementation_name": "cpython",
    "platform_python_implementation": "CPython", "python_version": "3.11",
    "python_full_version": "3.11.14", "implementation_version": "3.11.14",
    "platform_release": "", "platform_version": "", "extra": "",
}


@dataclass(frozen=True)
class Node:
    name: str
    version: str
    source: str


@dataclass(frozen=True)
class Edge:
    parent: Node
    child: Node
    marker: str | None = None
    extra: str | None = None          # parent 의 optional-dependencies[extra] 로 생긴 간선
    group: str | None = None          # parent 의 dev-dependencies[group] 로 생긴 간선
    wants: tuple[str, ...] = ()       # child 에 요청한 extra (예: uvicorn[standard])

    def applies(self, env: dict) -> bool:
        return self.marker is None or Marker(self.marker).evaluate(env)


@dataclass(frozen=True)
class Constraint:
    name: str
    specifier: str | None
    marker: str | None
    group: str | None                 # None 이면 실행용, 아니면 개발용 묶음 이름


@dataclass
class Lock:
    nodes: list[Node]
    edges: list[Edge]
    root: Node
    root_constraints: dict[str, Constraint]
    _parents: dict[str, list[Edge]] = field(default_factory=dict, repr=False)

    def __post_init__(self):
        idx = defaultdict(list)
        for e in self.edges:
            idx[e.child.name].append(e)
        self._parents = dict(idx)

    def nodes_named(self, name: str) -> list[Node]:
        return [n for n in self.nodes if n.name == name]

    def parents_of(self, name: str) -> list[Edge]:
        return self._parents.get(name, [])

    def reachable(self, env: dict, include_dev: bool = True) -> set[Node]:
        """루트에서 출발해 env 에서 실제로 설치되는 노드. 요청된 extra 의 간선만 따라간다."""
        out_edges = defaultdict(list)
        for e in self.edges:
            out_edges[e.parent].append(e)
        seen: set[Node] = {self.root}
        wanted: dict[Node, set[str]] = defaultdict(set)
        queue = deque([self.root])
        while queue:
            node = queue.popleft()
            for e in out_edges[node]:
                if e.group and (not include_dev or node is not self.root):
                    continue
                if e.extra and e.extra not in wanted[node]:
                    continue
                if not e.applies(env):
                    continue
                new_wants = set(e.wants) - wanted[e.child]
                if e.child not in seen or new_wants:
                    seen.add(e.child)
                    wanted[e.child] |= new_wants
                    queue.append(e.child)
        return seen

    def scope(self, name: str, env: dict) -> str | None:
        """runtime(실행 때 설치), dev(개발용 묶음으로만), None(이 환경에 설치 안 됨)."""
        if any(n.name == name for n in self.reachable(env, include_dev=False)):
            return "runtime"
        if any(n.name == name for n in self.reachable(env, include_dev=True)):
            return "dev"
        return None


def _source(src: dict) -> str:
    for key in ("registry", "virtual", "editable", "path", "git", "url", "directory"):
        if key in src:
            return f"{key}+{src[key]}"
    return str(src)


def parse_lock(text: str) -> Lock:
    data = tomllib.loads(text)
    nodes: list[Node] = []
    by_name: dict[str, list[Node]] = defaultdict(list)
    for p in data["package"]:
        n = Node(p["name"], p.get("version", "0"), _source(p.get("source", {})))
        nodes.append(n)
        by_name[n.name].append(n)

    def target(dep: dict) -> Node:
        cands = by_name[dep["name"]]
        if len(cands) == 1:
            return cands[0]
        # 같은 이름이 여러 버전이면 잠금 파일이 version·source 로 어느 쪽인지 적어 둔다
        for c in cands:
            if c.version == dep.get("version") and ("source" not in dep or c.source == _source(dep["source"])):
                return c
        raise ValueError(f"{dep['name']} 의 버전을 정할 수 없다: {dep}")

    def edge(parent: Node, dep: dict, **kw) -> Edge:
        return Edge(parent, target(dep), dep.get("marker"), wants=tuple(dep.get("extra", ())), **kw)

    edges: list[Edge] = []
    root = None
    root_constraints: dict[str, Constraint] = {}
    for p, n in zip(data["package"], nodes):
        edges += [edge(n, d) for d in p.get("dependencies", [])]
        for extra, deps in p.get("optional-dependencies", {}).items():
            edges += [edge(n, d, extra=extra) for d in deps]
        for group, deps in p.get("dev-dependencies", {}).items():
            edges += [edge(n, d, group=group) for d in deps]
        if "virtual" in p.get("source", {}) or "editable" in p.get("source", {}):
            if root is None:
                root = n
                meta = p.get("metadata", {})
                for d in meta.get("requires-dist", []):
                    root_constraints[d["name"]] = Constraint(d["name"], d.get("specifier"), d.get("marker"), None)
                for group, deps in meta.get("requires-dev", {}).items():
                    for d in deps:
                        root_constraints.setdefault(d["name"], Constraint(d["name"], d.get("specifier"), d.get("marker"), group))
    if root is None:
        raise ValueError("루트 프로젝트(virtual/editable 출처)를 찾지 못했다")
    return Lock(nodes, edges, root, root_constraints)

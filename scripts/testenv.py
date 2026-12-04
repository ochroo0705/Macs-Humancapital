"""Local test environment with the real hosted architecture: gateway -> frp relay -> two tenants.

Everything runs on this PC, on loopback. State (databases aside) lives in testenv_data/ (git-ignored).

    python scripts/testenv.py setup      # once: frp binaries, certificate, registry, two tenant databases and configs
    python scripts/testenv.py up         # start everything (plugin, frps, gateway, 2 Django apps, 2 frpc)
    python scripts/testenv.py status     # which parts run, and a live check of both tenants through the gateway
    python scripts/testenv.py down       # stop everything
    python scripts/testenv.py reset      # stop, drop and rebuild both tenant databases (birch gets different people)
    python scripts/testenv.py birch-names  # re-apply birch's different names only
    python scripts/testenv.py mcp-token acme [admin]  # issue an MCP token for a tenant user (printed once)

MCP is on for acme only (MCP_TENANTS; TESTENV_MCP_TENANTS=acme,birch overrides it for one run).

Open https://acme.hc.localhost/ and https://birch.hc.localhost/ in Chrome or Edge (they resolve *.localhost
themselves). The certificate is self-signed: accept the browser warning once per host name.
Plain Python and curl do not resolve *.localhost; use `curl --resolve acme.hc.localhost:443:127.0.0.1 -k ...`.

Environment overrides: TESTENV_GATEWAY_PORT (default 443; use 9443 when 443 is taken).
"""

from __future__ import annotations

import argparse
import datetime
import http.client
import ipaddress
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "testenv_data"
PY = sys.executable
BASE_DOMAIN = "hc.localhost"
GATEWAY_PORT = int(os.environ.get("TESTENV_GATEWAY_PORT", "443"))
PLUGIN_PORT = 8091
FRPS_BIND, FRPS_VHOST = 7000, 7080
TENANTS = {"acme": {"port": 18001, "name": "Acme LLC", "db": "info_hr_testenv_acme"},
           "birch": {"port": 18002, "name": "Birch LLC", "db": "info_hr_testenv_birch"}}
# Tenants that get MCP at /api/mcp (MCP_ENABLED=true in the process environment only; nothing is written to files).
# Override with TESTENV_MCP_TENANTS=acme,birch (a comma list; an empty value turns MCP off everywhere).
MCP_TENANTS: tuple[str, ...] = ("acme",)
if "TESTENV_MCP_TENANTS" in os.environ:
    MCP_TENANTS = tuple(s.strip() for s in os.environ["TESTENV_MCP_TENANTS"].split(",") if s.strip())
FRP_SOURCE_HINT = "Download frp v0.72.0 (windows_amd64) and put frps.exe and frpc.exe into testenv_data/bin/"
FRP_FALLBACK = Path(os.environ.get("TESTENV_FRP_DIR", ""))
PIDS = DATA / "pids.json"
CREATE_FLAGS = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | NEW_PROCESS_GROUP | NO_WINDOW


def gateway_url() -> str:
    return f"https://localhost:{GATEWAY_PORT}" if GATEWAY_PORT != 443 else "https://localhost"


def tenant_url(slug: str) -> str:
    return f"https://{slug}.{BASE_DOMAIN}" + ("" if GATEWAY_PORT == 443 else f":{GATEWAY_PORT}")


def run(args: list[str], *, env: dict[str, str] | None = None, cwd: Path = ROOT, capture: bool = False,
        allow: str = ""):
    """Run a command; stop with its output when it fails, unless the failure text contains `allow`."""
    full_env = {**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})}
    result = subprocess.run(args, cwd=cwd, env=full_env, capture_output=capture, text=True, encoding="utf-8")  # noqa: S603
    if result.returncode != 0 and not (allow and allow in (result.stderr or "")):
        tail = (result.stdout or "")[-600:] + (result.stderr or "")[-1200:]
        raise SystemExit(f"command failed ({result.returncode}): {' '.join(args[:4])} ...\n{tail}")
    return result


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_pids() -> dict[str, int]:
    try:
        return json.loads(PIDS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def pid_alive(pid: int) -> bool:
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)  # noqa: S603, S607
    return str(pid) in out.stdout


def port_open(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def wait_port(port: int, what: str, seconds: int = 40) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if port_open(port):
            return
        time.sleep(0.5)
    raise SystemExit(f"{what} did not open port {port} within {seconds} s. See testenv_data/logs/.")


# ---------------------------------------------------------------- setup

def make_certificate() -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    certs = DATA / "certs"
    certs.mkdir(parents=True, exist_ok=True)
    if (certs / "cert.pem").exists() and (certs / "key.pem").exists():
        return
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"*.{BASE_DOMAIN}")])
    san = x509.SubjectAlternativeName([
        x509.DNSName(BASE_DOMAIN), x509.DNSName(f"*.{BASE_DOMAIN}"), x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
    ])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=825)).add_extension(san, critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    (certs / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (certs / "key.pem").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
    print("certificate: made (self-signed, 825 days)")


def copy_frp() -> None:
    bin_dir = DATA / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for exe in ("frps.exe", "frpc.exe"):
        if (bin_dir / exe).exists():
            continue
        source = FRP_FALLBACK / exe if str(FRP_FALLBACK) else None
        if source is None or not source.exists():
            raise SystemExit(f"{exe} is missing. {FRP_SOURCE_HINT} (or set TESTENV_FRP_DIR to the folder that has it).")
        shutil.copy2(source, bin_dir / exe)
    print("frp binaries: in place")


def copy_build() -> str:
    dist = ROOT / "web" / "dist"
    manifest = dist / "build.json"
    if not manifest.exists():
        raise SystemExit("web/dist/build.json is missing. Run `npm run build` in web/ first.")
    digest = json.loads(manifest.read_text(encoding="utf-8"))["hash"]
    target = DATA / "builds" / digest
    if not target.exists():
        shutil.copytree(dist, target)
    print(f"frontend build: {digest}")
    return digest


def write_frps_config() -> None:
    text = (ROOT / "deploy" / "frp" / "frps.toml").read_text(encoding="utf-8")
    text, count = re.subn(r'(?m)^subDomainHost\s*=.*$', f'subDomainHost = "{BASE_DOMAIN}"', text)
    if count != 1:
        raise SystemExit("deploy/frp/frps.toml: expected exactly one subDomainHost line.")
    (DATA / "frps.toml").write_text(text, encoding="utf-8")


def registry_cli(*args: str) -> subprocess.CompletedProcess:
    return run([PY, "-m", "gateway.registry_cli", "--db", str(DATA / "registry.sqlite3"), *args],
               env={"PYTHONPATH": str(ROOT)}, capture=True)


def setup_tenants(force_tokens: bool) -> None:
    listing = registry_cli("list").stdout
    for slug, info in TENANTS.items():
        folder = DATA / "tenants" / slug
        folder.mkdir(parents=True, exist_ok=True)
        token_file = folder / "token.txt"
        if token_file.exists() and not force_tokens and re.search(rf"\b{slug}\b", listing):
            token = token_file.read_text(encoding="utf-8").strip()
        else:
            out = registry_cli("add", slug, "--name", info["name"], "--contact", "testenv@example.invalid").stdout
            match = re.search(r"([A-Za-z0-9_\-]{32,})", out)
            if not match:
                raise SystemExit(f"could not read the token from registry_cli add {slug}")
            token = match.group(1)
            token_file.write_text(token, encoding="utf-8")
        env_file = folder / ".env"
        env_file.touch()
        run([PY, "app/manage.py", "hc_tenant_setup", "--slug", slug, "--base-domain", BASE_DOMAIN,
             "--relay-host", "127.0.0.1", "--relay-port", str(FRPS_BIND), "--local-port", str(info["port"]),
             "--token", token, "--env-file", str(env_file), "--out", str(folder),
             "--frpc-exe", str(DATA / "bin" / "frpc.exe"), "--registry-url", gateway_url()],
            env={"DJANGO_DEBUG": "false"}, capture=True,
            allow="registry report failed")  # the gateway is not running yet: files are written, the app reports at start
        extra = {"DJANGO_DEBUG": "false", "DJANGO_DB_NAME": info["db"], "SSL_CERT_FILE": str(DATA / "certs" / "cert.pem"),
                 "DJANGO_ALLOWED_HOSTS": f"{slug}.{BASE_DOMAIN},localhost,127.0.0.1"}
        if GATEWAY_PORT != 443:
            extra["TESTENV_PUBLIC_PORT"] = str(GATEWAY_PORT)
        (folder / "run.env").write_text("\n".join(f"{k}={v}" for k, v in extra.items()) + "\n", encoding="utf-8")
        print(f"tenant {slug}: registered, configured (port {info['port']}, database {info['db']})")


def _db_login() -> dict[str, str]:
    url = read_env_file(ROOT / ".env")["DATABASE_URL"]
    match = re.match(r"postgres(?:ql)?://([^:]+):([^@]+)@([^:/]+):?(\d*)/(.+)", url)
    if not match:
        raise SystemExit("DATABASE_URL in .env is not a postgres:// URL.")
    return {"user": match[1], "password": match[2], "host": match[3], "port": match[4] or "5432", "source": match[5]}


def _pg_tool(name: str) -> str:
    found = shutil.which(name) or next(iter(sorted(Path("C:/Program Files/PostgreSQL").glob(f"*/bin/{name}.exe"))), None)
    if not found:
        raise SystemExit(f"{name} not found. Install the PostgreSQL client tools or add them to PATH.")
    return str(found)


BIRCH_GIVEN = ["Тулга", "Номин", "Эрдэнэ", "Саруул", "Билгүүн", "Хулан", "Дөлгөөн", "Золбоо", "Оюу", "Мөнхцэцэг",
               "Ганзориг", "Алтанчимэг", "Батсүх", "Урнаа", "Чинзориг", "Янжмаа"]
BIRCH_FAMILY = ["Лувсангийн", "Цэрэнгийн", "Дашдоржийн", "Нямын", "Пүрэвийн", "Содномын", "Гомбын", "Жамсрангийн"]


def make_birch_different(login: dict[str, str], db: str) -> None:
    """Replace every employee's name in `db`, so the two tenants show different people (a leak is then visible)."""
    import psycopg

    with psycopg.connect(host=login["host"], port=login["port"], dbname=db, user=login["user"],
                         password=login["password"]) as conn:
        rows = conn.execute("select employee_id from employee order by employee_id").fetchall()
        for index, (pk,) in enumerate(rows):
            given = BIRCH_GIVEN[(index * 5 + 3) % len(BIRCH_GIVEN)]
            family = BIRCH_FAMILY[(index * 3 + 1) % len(BIRCH_FAMILY)]
            conn.execute("update employee set name=%s, surname=%s, fullname=%s where employee_id=%s",
                         (given, family, f"{family:<25}, {given}", pk))
        conn.execute("update employee set empno = 'B' || empno where empno is not null and empno not like 'B%'")


def build_databases() -> None:
    """Give each tenant its own database: a copy of the demo database (info_hr_demo from .env).

    A fresh `scripts/demo.py reset` is not used: its seed_demo step stops with a leave-balance error since
    the date moved past the seed's assumptions (the same cause as the failing test_seed_demo tests).
    """
    import psycopg

    login = _db_login()
    dump = DATA / "demo.dump"
    env = {"PGPASSWORD": login["password"]}
    conn_args = ["-h", login["host"], "-p", login["port"], "-U", login["user"]]
    print(f"dumping {login['source']} ...")
    run([_pg_tool("pg_dump"), *conn_args, "-Fc", "-f", str(dump), login["source"]], env=env)
    with psycopg.connect(host=login["host"], port=login["port"], dbname="postgres", user=login["user"],
                         password=login["password"], autocommit=True) as conn:
        for info in TENANTS.values():
            conn.execute(f'DROP DATABASE IF EXISTS "{info["db"]}" WITH (FORCE)')
            conn.execute(f'CREATE DATABASE "{info["db"]}"')
    for info in TENANTS.values():
        print(f"restoring into {info['db']} ...")
        run([_pg_tool("pg_restore"), *conn_args, "-d", info["db"], "--no-owner", str(dump)], env=env)
    dump.unlink(missing_ok=True)
    make_birch_different(login, TENANTS["birch"]["db"])
    for slug, info in TENANTS.items():  # tell the two tenants apart on screen
        code = ("from employees.models import CompanySettings as C; "
                f"C.objects.update_or_create(pk=1, defaults={{'name': {info['name']!r}}})")
        run([PY, "app/manage.py", "shell", "-c", code], env={"DJANGO_DB_NAME": info["db"], "DJANGO_DEBUG": "true"})


def cmd_setup(args: argparse.Namespace) -> None:
    if not (ROOT / ".env").exists():
        raise SystemExit(".env is missing in the repo root (DATABASE_URL and DJANGO_SECRET_KEY come from it).")
    (DATA / "logs").mkdir(parents=True, exist_ok=True)
    copy_frp()
    make_certificate()
    copy_build()
    write_frps_config()
    setup_tenants(force_tokens=False)
    if not args.keep_databases:
        build_databases()
    print("\nSetup done. Start it with:  python scripts/testenv.py up")


# ---------------------------------------------------------------- up / down

def spawn(name: str, command: list[str], *, env: dict[str, str], cwd: Path = ROOT) -> None:
    log = open(DATA / "logs" / f"{name}.log", "ab")  # noqa: SIM115 (stays open for the child)
    proc = subprocess.Popen(command, cwd=cwd, env={**os.environ, "PYTHONIOENCODING": "utf-8", **env},  # noqa: S603
                            stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=CREATE_FLAGS)
    pids = load_pids()
    pids[name] = proc.pid
    PIDS.write_text(json.dumps(pids), encoding="utf-8")
    print(f"started {name} (pid {proc.pid})")


def tenant_env(slug: str) -> dict[str, str]:
    folder = DATA / "tenants" / slug
    values = read_env_file(folder / ".env")
    values.update(read_env_file(folder / "run.env"))
    if GATEWAY_PORT != 443:
        origin = f"https://{slug}.{BASE_DOMAIN}:{GATEWAY_PORT}"
        values["DJANGO_CSRF_TRUSTED_ORIGINS"] = f"{values.get('DJANGO_CSRF_TRUSTED_ORIGINS', '')},{origin}".strip(",")
    if slug in MCP_TENANTS:
        values["MCP_ENABLED"] = "true"
    return values


def cmd_up(_: argparse.Namespace) -> None:
    if not (DATA / "tenants" / "acme" / "run.env").exists():
        raise SystemExit("Not set up yet. Run: python scripts/testenv.py setup")
    if any(pid_alive(p) for p in load_pids().values()):
        raise SystemExit("Some parts still run. Run `python scripts/testenv.py down` first (or `status`).")
    for port in (PLUGIN_PORT, FRPS_BIND, FRPS_VHOST, GATEWAY_PORT, *[t["port"] for t in TENANTS.values()]):
        if port_open(port):
            raise SystemExit(f"Port {port} is already in use by something else. Free it, or set TESTENV_GATEWAY_PORT.")
    (DATA / "logs").mkdir(parents=True, exist_ok=True)
    digest = copy_build()  # picks up a newer `npm run build`
    write_frps_config()
    registry = str(DATA / "registry.sqlite3")
    cert, key = str(DATA / "certs" / "cert.pem"), str(DATA / "certs" / "key.pem")
    spawn("plugin", [PY, "-m", "gateway"], env={"GATEWAY_MODE": "plugin", "GATEWAY_REGISTRY": registry,
                                                "GATEWAY_PLUGIN_PORT": str(PLUGIN_PORT), "PYTHONPATH": str(ROOT)})
    wait_port(PLUGIN_PORT, "registry plugin")
    spawn("frps", [str(DATA / "bin" / "frps.exe"), "-c", str(DATA / "frps.toml")], env={})  # cwd=ROOT: custom404Page path
    wait_port(FRPS_VHOST, "frps")
    spawn("gateway", [PY, "-m", "gateway"], env={
        "GATEWAY_REGISTRY": registry, "GATEWAY_BASE_DOMAIN": BASE_DOMAIN, "GATEWAY_HOST": "127.0.0.1",
        "GATEWAY_PORT": str(GATEWAY_PORT), "GATEWAY_BUILDS": "testenv_data/builds",
        "GATEWAY_TLS_CERT": cert, "GATEWAY_TLS_KEY": key, "PYTHONPATH": str(ROOT)})
    wait_port(GATEWAY_PORT, "gateway")
    for slug, info in TENANTS.items():
        spawn(f"django-{slug}", [PY, "-m", "uvicorn", "config.asgi:application", "--host", "127.0.0.1",
                                 "--port", str(info["port"]), "--no-access-log"],
              env=tenant_env(slug), cwd=ROOT / "app")
    for info in TENANTS.values():
        wait_port(info["port"], "a tenant app", 90)
    for slug in TENANTS:
        spawn(f"frpc-{slug}", [str(DATA / "bin" / "frpc.exe"), "-c", str(DATA / "tenants" / slug / "frpc.toml")], env={})
    time.sleep(4)
    print(f"\nFrontend build in use: {digest}")
    cmd_status(argparse.Namespace())


def cmd_down(_: argparse.Namespace) -> None:
    pids = load_pids()
    for name in reversed(list(pids)):
        if pid_alive(pids[name]):
            subprocess.run(["taskkill", "/PID", str(pids[name]), "/T", "/F"], capture_output=True)  # noqa: S603, S607
            print(f"stopped {name}")
    PIDS.write_text("{}", encoding="utf-8")


def cmd_mcp_token(args: argparse.Namespace) -> None:
    slug, username = args.slug, args.username
    if slug not in TENANTS:
        raise SystemExit(f"unknown tenant {slug!r}: use one of {', '.join(TENANTS)}")
    env = {**tenant_env(slug), "DJANGO_DEBUG": "true", "DJANGO_DB_NAME": TENANTS[slug]["db"]}
    code = ("from accounts.models import User; from hr_mcp.tokens import issue_token; "
            f"u = User.objects.get(username={username!r}); row, raw = issue_token(u, 'testenv'); "
            "print('MCP_TOKEN=' + raw)")
    out = run([PY, "app/manage.py", "shell", "-c", code], env=env, capture=True).stdout
    match = re.search(r"^MCP_TOKEN=(\S+)$", out, re.M)
    if not match:
        raise SystemExit("could not issue a token (is the user name right?)")
    print(f"Token for {username} on {slug} (shown once; it is not stored anywhere, so copy it now):")
    print(match.group(1))


def cmd_birch_names(_: argparse.Namespace) -> None:
    make_birch_different(_db_login(), TENANTS["birch"]["db"])
    print("birch: employee names replaced")


def cmd_reset(args: argparse.Namespace) -> None:
    cmd_down(args)
    build_databases()


# ---------------------------------------------------------------- status

def fetch(host: str, path: str) -> tuple[int | str, str]:
    context = ssl.create_default_context(cafile=str(DATA / "certs" / "cert.pem"))
    try:
        conn = http.client.HTTPSConnection("127.0.0.1", GATEWAY_PORT, context=context, timeout=15)
        conn.request("GET", path, headers={"Host": host})
        resp = conn.getresponse()
        return resp.status, resp.read(400).decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        return type(exc).__name__, ""


def cmd_status(_: argparse.Namespace) -> None:
    pids = load_pids()
    for name, pid in pids.items():
        print(f"{name:14} {'running' if pid_alive(pid) else 'NOT running'} (pid {pid})")
    if not pids:
        print("nothing started (python scripts/testenv.py up)")
        return
    print()
    for slug in TENANTS:
        host = f"{slug}.{BASE_DOMAIN}"
        meta, body = fetch(host, "/api/v1/meta")
        page, _ = fetch(host, "/")
        print(f"{slug:6} {tenant_url(slug)}/   page {page}   /api/v1/meta {meta} {body[:90].strip() if meta == 200 else body[:60]}")
        mcp_state = "on" if slug in MCP_TENANTS else "off"
        print(f"{'':6} MCP {mcp_state}   {tenant_url(slug)}/api/mcp")
    print(f"\nRegistry versions (a tenant reports its version when its app starts):")
    print(registry_cli("list").stdout.strip())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("setup")
    p.add_argument("--keep-databases", action="store_true", help="do not drop and rebuild the tenant databases")
    p.set_defaults(func=cmd_setup)
    for name, func in (("birch-names", cmd_birch_names), ("up", cmd_up), ("down", cmd_down), ("status", cmd_status), ("reset", cmd_reset)):
        sub.add_parser(name).set_defaults(func=func)
    p = sub.add_parser("mcp-token", help="issue an MCP token for a tenant user (shown once)")
    p.add_argument("slug", help="tenant slug, for example acme")
    p.add_argument("username", nargs="?", default="admin")
    p.set_defaults(func=cmd_mcp_token)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

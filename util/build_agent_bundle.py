"""Package the standalone stdio client without any profiles or host state."""
from pathlib import Path
import gzip
import hashlib
import io
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
MODULES = """agent_client_api agent_command_executor agent_mcp_server dm_seal human_accounts
inventory_cache inventory_types light_client_bootstrap light_client_runtime local_auth
name_display places plugin_credentials plugin_files plugin_network plugin_package
plugin_permissions plugin_resident plugin_sandbox plugin_standing plugin_surface
recovery_phrase resident_menu search_catalog solana_wallet subscription_init""".split()
HELPERS = """trust_directory_node.py create_sprawl_identity_config.sh register_sprawl_identity.py
register_sprawl_identity.sh search_sprawl_surnames.sh sprawl_client_config_paths.sh""".split()


def build(destination):
    source = ROOT / "src"
    files = {"sprawl_" + module + ".py": (source / ("sprawl_" + module + ".py")).read_bytes()
             for module in MODULES}
    files.update({"util/" + helper: (ROOT / "util" / helper).read_bytes() for helper in HELPERS})
    files["sprawl_light_client_schema_v1.sql"] = (ROOT / "sprawl_light_client_schema_v1.sql").read_bytes()
    files["requirements.txt"] = b"cryptography>=42\nfastapi>=0.115,<1\npydantic>=2,<3\n"
    with destination.open("wb") as output, gzip.GzipFile(filename="", fileobj=output, mode="wb", mtime=0) as stream:
        with tarfile.open(fileobj=stream, mode="w") as archive:
            for name, data in sorted(files.items()):
                entry = tarfile.TarInfo("cyberspace-agent/" + name)
                entry.size = len(data)
                entry.mode = 0o755 if name.endswith(".sh") else 0o644
                archive.addfile(entry, io.BytesIO(data))
    print(hashlib.sha256(destination.read_bytes()).hexdigest())


if __name__ == "__main__":
    build(Path(sys.argv[1]))

import pytest
from app.vcfdt.parsers import (
    parse_depot_id, parse_help, parse_table, parse_version, strip_ansi,
)

ESX_HELP = """*********Welcome to VCF Download Tool***********
Version: 9.1.1.0200.25801073
Usage:
vcf-download-tool esx download [-h] [--ceip=<ceip>] -(d=<depotStore>) (DEPOT) [PROXY] (--force)

Description:
Downloads the ESX binaries and metadata from the specified sources.

      --ceip=<ceip>
                    Enable or disable the Customer Experience Improvement
                      Program (CEIP). Valid values: ENABLE, DISABLE
  * -d, --depot-store=<depotStore>
                    Directory where all binaries and metadata downloaded by
                      the VCF Download Tool will be stored.
  -f, --force       Option to clean up existing content and then download.
  -h, --help        Displays a help message and exits.
[DEPOT] Depot authentication settings:
  * --depot-download-activation-code-file=<file>
                    Path to text file containing single line with depot
                      activation code.
[PROXY] Proxy configuration settings:
      --proxy-https Specifies whether the proxy server is configured for HTTPS.
      --proxy-user-password-file=<proxyPasswordFile>
                    Path to a text file containing the password.
  * -r, --proxy-user=<proxyUser>
                    Username required to authenticate to the proxy server.
"""

ROOT_HELP = """Usage: vcf-download-tool [-hv] [COMMAND]
  -h, --help      Show this help message and exit.
  -v, --version   Print version information and exit.
Commands:
  binaries       Download, upload, list and manage binaries.
  depot          Manage content in a connected software depot.
  metadata       Download and manage metadata.
  releases       List VCF releases.
  esx            ESX binaries and metadata.
  artifacts      Workload component artifacts.
  configuration  Tool configuration.
"""


def test_parse_help_options():
    h = parse_help(ESX_HELP)
    names = {o["name"]: o for o in h["options"]}
    assert set(names) >= {"ceip", "depot-store", "force", "depot-download-activation-code-file",
                          "proxy-https", "proxy-user-password-file", "proxy-user"}
    assert "help" not in names
    assert names["depot-store"]["takes_value"] is True
    assert names["depot-store"]["short"] == "-d"
    assert names["force"]["takes_value"] is False
    assert "Customer Experience" in names["ceip"]["help"]
    assert names["proxy-user-password-file"]["secret"] is True
    assert names["depot-download-activation-code-file"]["secret"] is True
    assert names["depot-store"]["secret"] is False
    assert names["ceip"]["choices"] == ["ENABLE", "DISABLE"]
    assert names["proxy-user"]["group"].startswith("[PROXY]")


def test_parse_help_subcommands():
    h = parse_help(ROOT_HELP)
    assert h["commands"][:3] == ["binaries", "depot", "metadata"]
    assert "configuration" in h["commands"]


def test_release_versions_real_912_output_newest_first():
    from app.vcfdt.parsers import parse_release_versions
    out = ("*********Welcome to VCF Download Tool***********\nVersion: 9.1.2.0.25936684\nValidating depot credentials.\n"
           "Depot credentials are valid.\nDownloading unified release manifest file.\n"
           "Successfully downloaded unified release manifest file.\n9.1.2.0\n9.0.1.0\n9.1.10.0\n5.2.1.0\n4.5.2.0\n9.1.1.0\n\n"
           "Log file: /home/ubuntu/VCF-Download/log/vdt.log\n")
    assert parse_release_versions(out) == ["9.1.10.0", "9.1.2.0", "9.1.1.0", "9.0.1.0", "5.2.1.0", "4.5.2.0"]
    table = "-----\nVersion  | Release Date | Name\n-----\n9.1.2.0  | 11/24/2026   | VCF\n9.1.1.0  | 09/30/2026   | VCF\n-----\n"
    assert parse_release_versions(table) == ["9.1.2.0", "9.1.1.0"]
    assert parse_release_versions("ERROR: Authentication failed") == []


def test_parse_version():
    assert parse_version(ESX_HELP) == "9.1.1.0200.25801073"
    assert parse_version("VCF Download Tool 9.0.1.0.24962180\n") == "9.0.1.0.24962180"
    assert parse_version("nothing") is None


ASCII_TABLE = """
Welcome to VCF Download Tool
+----------------+--------------+--------------+----------+---------+--------------------------------------+
| Component      | Version      | Release Date | Size     | Type    | ID                                   |
+----------------+--------------+--------------+----------+---------+--------------------------------------+
| VCENTER        | 9.1.0.0      | 05/27/2026   | 12.5 GiB | INSTALL | 0b1c6f3e-1111-4c1d-9f00-aaaaaaaaaaaa |
| NSX_T_MANAGER  | 9.1.0.0      | 05/27/2026   | 11.2 GiB | INSTALL | 7d2e9a10-2222-4c1d-9f00-bbbbbbbbbbbb |
+----------------+--------------+--------------+----------+---------+--------------------------------------+
"""

ALIGNED_TABLE = """Listing binaries...
Component        Version    Release Date  Size      Type     ID
---------        -------    ------------  ----      ----     --
VCENTER          9.1.0.0    05/27/2026    12.5 GiB  INSTALL  0b1c6f3e-1111
SDDC_MANAGER_VCF 9.1.0.0    05/27/2026    2 GiB     INSTALL  9f9f9f9f-3333

Total: 2
"""


def test_parse_ascii_table():
    t = parse_table(ASCII_TABLE)
    assert t["columns"] == ["Component", "Version", "Release Date", "Size", "Type", "ID"]
    assert len(t["rows"]) == 2
    assert t["rows"][1]["Component"] == "NSX_T_MANAGER"
    assert t["rows"][0]["Size"] == "12.5 GiB"


def test_parse_aligned_table():
    t = parse_table(ALIGNED_TABLE)
    assert t["columns"][:2] == ["Component", "Version"]
    assert [r["Component"] for r in t["rows"]] == ["VCENTER", "SDDC_MANAGER_VCF"]
    assert t["rows"][0]["Size"] == "12.5 GiB"
    assert t["rows"][1]["ID"] == "9f9f9f9f-3333"


def test_parse_table_none():
    assert parse_table("no tables here\njust text")["rows"] == []


def test_parse_depot_id_variants():
    assert parse_depot_id("Software Depot ID: 4f0c2a9e-7d3b-4b8f-9a61-2c5e8d1f0b77\n") == \
        "4f0c2a9e-7d3b-4b8f-9a61-2c5e8d1f0b77"
    assert parse_depot_id("Generated software depot id:\n  ABCD-1234-EFGH-5678\nRegister at https://x") == \
        "ABCD-1234-EFGH-5678"
    assert parse_depot_id("error: nothing") is None


def test_strip_ansi():
    assert strip_ansi("\x1b[32mOK\x1b[0m") == "OK"


# ------------------------------------------------------------ plain-language hints for tool errors
from app.vcfdt.parsers import explain  # noqa: E402

REAL_CEIP_CRASH = """*********Welcome to VCF Download Tool***********
Version: 9.1.2.0.25936684
Do you want to enable CEIP(Y/N)?
NoSuchElementException: No line found while processing argument at or before arg[3]"""


@pytest.mark.parametrize("out,needle", [
    (REAL_CEIP_CRASH, "ceip"),
    ("Confirm Software depot ID regeneration. Current activation code will be invalidated. (Y/N)?\nERROR: No line found", "already has"),
    ("ERROR: Fail to parse Depot access activation code in file /x.txt", "activation code"),
    ("ERROR: Authentication failed: invalid activation code", "activation code"),
    ("java.net.UnknownHostException: dl.broadcom.com", "internet"),
    ("Connection timed out: connect", "internet"),
    ("No space left on device", "disk"),
    ("java.nio.file.AccessDeniedException: /var/www/vcf-depot/PROD", "permission"),
])
def test_explain_known_errors(out, needle):
    h = explain(out)
    assert h and needle in (h["title"] + " " + h["fix"]).lower()


def test_explain_unknown_returns_none():
    assert explain("Download completed successfully.") is None


REAL_DEPOT_ID_GET = """*********Welcome to VCF Download Tool***********

Version: 9.1.2.0.25936684
Use this link to register https://vcf.broadcom.com/vcf/clm/download-manager/register?serviceId=21ae23cd-6da9-485d-a072-4ee76958a6f1. Alternatively login at https://vcf.broadcom.com, select Software depot Registration and use this Software depot ID: 21ae23cd-6da9-485d-a072-4ee76958a6f1

Log file: /home/ubuntu/VCF-Download/log/vdt.log
"""
REAL_REGEN_PROMPT = """Version: 9.1.2.0.25936684
Confirm Software depot ID regeneration. Current activation code will be invalidated. (Y/N)?
ERROR: No line found
"""


def test_parse_depot_id_real_9_1_2_output():
    assert parse_depot_id(REAL_DEPOT_ID_GET) == "21ae23cd-6da9-485d-a072-4ee76958a6f1"


def test_parse_depot_id_never_returns_a_word():
    # the old regex returned "regeneration" for this
    assert parse_depot_id(REAL_REGEN_PROMPT) is None


def test_parse_registration_url():
    from app.vcfdt.parsers import parse_registration_url
    assert parse_registration_url(REAL_DEPOT_ID_GET) == \
        "https://vcf.broadcom.com/vcf/clm/download-manager/register?serviceId=21ae23cd-6da9-485d-a072-4ee76958a6f1"
    assert parse_registration_url("nothing") is None

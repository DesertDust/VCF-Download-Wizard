"""Real vcf-download-tool 9.1.2 'binaries list' output (pipe rows without outer borders, plain dash rulers)."""
from app.vcfdt.parsers import parse_table

REAL_BINARIES_LIST_912 = """*********Welcome to VCF Download Tool***********

Version: 9.1.2.0.25936684
Validating depot credentials.
Depot credentials are valid.
Downloading product version catalog file.
Successfully downloaded product version catalog file.
Downloading unified release manifest file.
Successfully downloaded unified release manifest file.
-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------
ID                                   | Component                         | Component Full Name                    | Version             | Release Date | Size       | Type   
-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------
4690f441-0ee9-5009-90e3-a9656165e5e3 | VCF_OBSERVABILITY_DATA_PLATFORM   | Real-time metrics                      | 9.1.2.0.25946711    | 11/24/2026   |    1.9 GiB | INSTALL
ec29e932-3b19-55a7-8ca5-6b856d6da112 | VCF_FLEET_LCM                     | Fleet lifecycle                        | 9.1.2.0.25936692    | 11/24/2026   |  662.7 MiB | INSTALL
f859ed1d-5b10-57dc-843b-3aa321dd7147 | VSP                               | VCF services runtime                   | 9.1.2.0.25927683    | 11/24/2026   |   17.1 GiB | INSTALL
4d861548-8740-5709-8284-54f4f4577a7d | VCFDT                             | VCF download tool                      | 9.1.2.0.25936684    | 11/24/2026   |  508.2 MiB | INSTALL
40446104-f7fd-5717-a911-becff7930cef | NSX_T_MANAGER                     | VMware NSX                             | 9.1.2.0.25929667    | 11/24/2026   |    8.4 GiB | INSTALL
f54f0646-d60c-533f-aa69-efd7a880f388 | VSAN_FILE_SERVICES                | VMware vSAN File Services              | 9.1.2.0.25946735    | 11/24/2026   |  780.0 MiB | INSTALL
557423a2-0004-544a-b011-3c2a3c770785 | VCF_OPS_CLOUD_PROXY               | Cloud proxy                            | 9.1.2.0.25946719    | 11/24/2026   |    3.1 GiB | INSTALL
6a9968c5-f115-5ec0-b5de-3e59e20c7b61 | VCF_SERVICE_VCD_MIGRATION_BACKEND | Migration service engine               | 9.1.2.0.25941159    | 11/24/2026   |  719.5 MiB | INSTALL
b8609b46-54c8-5b75-8fa5-7fec200f49fd | VCENTER                           | VMware vCenter                         | 9.1.2.0100.26005978 | 12/17/2026   |    9.7 GiB | INSTALL
2202cc25-ab2d-5204-9785-35f454fa964f | DEPOT_SERVICE                     | Software depot                         | 9.1.2.0.25936687    | 11/24/2026   |  880.5 MiB | INSTALL
a9722470-d82f-5a98-9cf5-bfb47809857c | VIDB                              | Identity broker                        | 9.1.2.0.25924814    | 11/24/2026   |  676.1 MiB | INSTALL
9120df96-c8dd-564e-90cb-d927a6f7fff3 | VRNI                              | VCF Operations for networks            | 9.1.2.0.25929615    | 11/24/2026   |   10.6 GiB | INSTALL
68204ad6-9c98-5374-aa4d-0845f3f2b70f | HCX                               | VMware Cloud Foundation Operations HCX | 9.1.2.0.25930811    | 11/24/2026   |    4.4 GiB | INSTALL
226733b4-2604-5305-bb43-73e5170c312c | VCF_SDDC_LCM                      | SDDC lifecycle                         | 9.1.2.0.25936689    | 11/24/2026   |  736.1 MiB | INSTALL
3b607486-7994-5af2-93ca-c039d46181ca | VRLI                              | Log management                         | 9.1.2.0.25946738    | 11/24/2026   |    3.1 GiB | INSTALL
8462e562-55be-52dd-a87f-65db66290318 | VCF_LICENSE_SERVER                | License server                         | 9.1.2.0.25946723    | 11/24/2026   |  840.8 MiB | INSTALL
0b1bdcff-8742-5fd9-8361-7059663e29a2 | TELEMETRY_ACCEPTOR                | Telemetry                              | 9.1.2.0.25885561    | 11/24/2026   |  128.8 MiB | INSTALL
c663d717-7bc7-52cc-bfd6-cf4c60ebcce2 | VCF_SALT                          | Salt master                            | 9.1.2.0.25946729    | 11/24/2026   |  463.2 MiB | INSTALL
a0eedd19-83f5-5bae-9693-322052d5e452 | NSX_ALB                           | Avi Load Balancer                      | 32.1.5.25903502     | 11/24/2026   |    3.9 GiB | INSTALL
f246a970-880d-5b1e-b58f-1d2e3539b27e | VCF_SALT_RAAS                     | Salt RaaS                              | 9.1.2.0.25946729    | 11/24/2026   |  661.3 MiB | INSTALL
184e4669-257e-5c5c-b858-72e550fa4cf3 | VCFMS_METRICS_STORE               | Real-time metrics store                | 9.1.2.0.25927683    | 11/24/2026   |  442.6 MiB | INSTALL
9eefaeeb-2d83-5016-b4ab-42e22e377ab6 | SDDC_MANAGER_VCF                  | SDDC Manager                           | 9.1.2.0.25936686    | 11/24/2026   |    2.3 GiB | INSTALL
4423a88f-ae43-53a7-be35-7b4923250a62 | VROPS                             | VCF Operations                         | 9.1.2.0.25946717    | 11/24/2026   |    3.0 GiB | INSTALL
f54faca3-7e47-5a31-9bbf-aa62eb631a6d | VRA                               | VCF Automation                         | 9.1.2.0.25941159    | 11/24/2026   |   18.7 GiB | INSTALL
-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------
24 elements                                                                                                                                                                  
-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------

Log file: /home/ubuntu/VCF-Download/log/vdt.log
"""


def test_real_912_binaries_table_is_parsed():
    t = parse_table(REAL_BINARIES_LIST_912)
    assert t["columns"] == ["ID", "Component", "Component Full Name", "Version", "Release Date", "Size", "Type"]
    assert len(t["rows"]) == 24
    first = t["rows"][0]
    assert first["ID"] == "4690f441-0ee9-5009-90e3-a9656165e5e3"
    assert first["Size"] == "1.9 GiB" and first["Type"] == "INSTALL"
    assert t["rows"][-1]["Component"] == "VRA"
    assert not any("elements" in r["ID"] for r in t["rows"])


def test_borderless_pipe_table_with_single_row():
    out = "------\nVersion | Name\n------\n9.1.2.0 | VMware Cloud Foundation\n------\n1 elements\n"
    t = parse_table(out)
    assert t["columns"] == ["Version", "Name"]
    assert t["rows"] == [{"Version": "9.1.2.0", "Name": "VMware Cloud Foundation"}]


def test_prose_with_a_pipe_is_not_a_table():
    assert parse_table("Use a | b in your shell\nnothing else")["rows"] == []

"""Catalog of every vcf-download-tool command and option (VCF Download Tool 9.x).

Source: Broadcom TechDocs "VCF Download Tool Command Reference Information" (9.1.x),
saved under docs/vcfdt-reference/. The GUI renders forms from this catalog; the
"Advanced" view additionally parses the live `--help` of the installed tool so
options added in newer tool builds are still reachable.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# ---------------------------------------------------------------- option model

FLAG = "flag"          # --x            (checkbox)
TEXT = "text"          # --x value
ENUM = "enum"          # --x one-of
PATH = "path"          # --x /path (on the VM)
VERSION = "version"    # --vcf-version a.b[.c[.d]][..a.b[.c[.d]]]
SECRET = "secret"      # value is written to a 0600 temp file; argv receives the path
MULTI = "multi"        # --x v1 --x v2  (list)


@dataclass(frozen=True)
class Option:
    name: str                      # long name without leading dashes
    kind: str
    help: str
    short: str | None = None
    choices: tuple[str, ...] = ()
    required: bool = False
    group: str = "Options"
    placeholder: str = ""

    @property
    def flag(self) -> str:
        return "--" + self.name

    def to_dict(self) -> dict:
        return {
            "name": self.name, "kind": self.kind, "help": self.help, "short": self.short,
            "choices": list(self.choices), "required": self.required, "group": self.group,
            "placeholder": self.placeholder,
        }


@dataclass(frozen=True)
class Command:
    key: str                       # "binaries list"
    help: str
    options: tuple[Option, ...] = ()
    fixed_args: tuple[str, ...] = ()   # always appended (e.g. --software-depot-id)
    needs_filter: bool = False         # tool requires at least one filter
    long_running: bool = False         # run as a background job on the VM
    since: str = ""                    # minimum tool version note
    filter_names: frozenset = field(default_factory=frozenset)

    @property
    def path(self) -> list[str]:
        return self.key.split()

    def option(self, name: str) -> Option | None:
        for o in self.options:
            if o.name == name:
                return o
        return None

    def to_dict(self) -> dict:
        return {
            "key": self.key, "help": self.help, "options": [o.to_dict() for o in self.options],
            "fixed_args": list(self.fixed_args), "needs_filter": self.needs_filter,
            "long_running": self.long_running, "since": self.since,
        }


# ---------------------------------------------------------------- value lists

BINARY_COMPONENTS = (
    "DEPOT_SERVICE", "ESX_HOST", "HCX", "NSX_T_MANAGER", "SDDC_MANAGER_VCF", "TELEMETRY_ACCEPTOR",
    "VCF_CONSUMPTION_CLI", "VCF_CONSUMPTION_CLI_PLUGINS", "VCF_FLEET_LCM", "VCF_LICENSE_SERVER",
    "VCF_OBSERVABILITY_DATA_PLATFORM", "VCF_OPS_CLOUD_PROXY", "VCF_SALT", "VCF_SALT_RAAS",
    "VCF_SDDC_LCM", "VCF_SERVICE_VCD_MIGRATION_BACKEND", "VCFDT", "VCFMS_METRICS_STORE", "VCENTER",
    "VIDB", "VMRC", "VMTOOLS", "VRA", "VRLI", "VRNI", "VRO", "VROPS", "VRSLCM", "VSP",
    "VSAN_ESA_WITNESS", "VSAN_FILE_SERVICES", "VSAN_OSA_WITNESS",
)

ARTIFACT_COMPONENTS = (
    "SUPERVISOR", "SUPERVISOR_SERVICE_VKS", "SUPERVISOR_SERVICE_LCI", "SUPERVISOR_SERVICE_ARGOCD",
    "SUPERVISOR_SERVICE_CONTOUR", "SUPERVISOR_SERVICE_SUPERVISOR_MANAGEMENT_PROXY",
    "SUPERVISOR_SERVICE_METRICS_AGGREGATOR", "SUPERVISOR_SERVICE_CA_CLUSTERISSUER",
    "SUPERVISOR_SERVICE_EXTDNS", "SUPERVISOR_SERVICE_HARBOR", "SUPERVISOR_SERVICE_NATIVE_OBJECT_STORE",
    "VKR", "VKS_STANDARD_PACKAGES", "VKSM_EXTENSIONS", "VCF_SERVICE_ARGOCD", "VCF_SERVICE_HARBOR",
    "VCF_SERVICE_SECRET_STORE", "VCF_SERVICE_METRICS_AGGREGATOR", "VCF_SERVICE_DATA_SERVICES",
    "VCF_SERVICE_PROTECTION_AND_RECOVERY", "VCF_SERVICE_VKSM_AUTO_ATTACH", "VCF_SERVICE_CONFIGURATION",
    "VCF_SERVICE_ENCRYPTION_MANAGEMENT", "VCF_SERVICE_VSAN_BACKEND", "VCF_SERVICE_NATIVE_OBJECT_STORE",
    "VCF_CONSUMPTION_CLI", "VCF_CONSUMPTION_CLI_PLUGINS",
)

ARTIFACT_CATEGORIES = ("SUPERVISOR", "VKS", "SUPERVISOR_SERVICE", "VCF_CLI", "VCF_SERVICE")
LCM = ("SDDC_MANAGER_VCF", "VRSLCM", "VCF_FLEET_LCM", "SELF")

# ---------------------------------------------------------------- option sets

DEPOT_STORE = Option("depot-store", PATH, "Local depot store directory on the VM (binaries + metadata).",
                     short="-d", required=True, group="Depot", placeholder="/var/www/vcf-depot")
DEPOT_STORE_OPT = Option(DEPOT_STORE.name, PATH, DEPOT_STORE.help, short="-d", group="Depot",
                         placeholder=DEPOT_STORE.placeholder)
DEPOT_FILE = Option("depot-file", PATH, "Path of the tar archive (export target / upload source).",
                    group="Depot", placeholder="/data/depot.tar")
DEPOT_FILE_REQ = Option(DEPOT_FILE.name, PATH, DEPOT_FILE.help, required=True, group="Depot",
                        placeholder=DEPOT_FILE.placeholder)
FORCE_CLEAN = Option("force", FLAG, "Clean up existing content first, then download.", short="-f", group="Depot")
FORCE_RESTART = Option("force", FLAG, "Restart from the beginning, discarding existing progress.",
                       short="-f", group="Depot")

AUTH_TOKEN = Option("depot-download-token-file", SECRET,
                    "Broadcom download token (legacy). Kept in memory, written to a 0600 temp file only while the command runs.",
                    group="Authentication")
AUTH_CODE = Option("depot-download-activation-code-file", SECRET,
                   "Activation code from VCF Business Services console (Software Depot Registrations).",
                   group="Authentication")
AUTH_DL = (AUTH_CODE, AUTH_TOKEN)

PROXY = (
    Option("proxy-server", TEXT, "Proxy FQDN:port.", short="-s", group="Proxy", placeholder="proxy.example.com:3128"),
    Option("proxy-https", FLAG, "Proxy uses HTTPS (proxy CA must be in the tool's JRE trust store).", group="Proxy"),
    Option("proxy-user", TEXT, "Proxy username.", short="-r", group="Proxy"),
    Option("proxy-user-password-file", SECRET, "Proxy password.", group="Proxy"),
)

CEIP = Option("ceip", ENUM, "Customer Experience Improvement Program participation.", choices=("ENABLE", "DISABLE"),
              group="General")

SDDC = (
    Option("sddc-manager-fqdn", TEXT, "SDDC Manager / VCF Installer FQDN.", short="-f", required=True, group="SDDC Manager"),
    Option("sddc-manager-user", TEXT, "SDDC Manager user.", short="-u", required=True, group="SDDC Manager",
           placeholder="admin@local"),
    Option("sddc-manager-user-password-file", SECRET, "SDDC Manager password.", required=True, group="SDDC Manager"),
)

OPS_AUTH = (
    Option("depot-fqdn", TEXT, "FQDN of the software depot instance.", group="Software depot"),
    Option("ops-fqdn", TEXT, "VCF Operations FQDN (used to obtain access tokens).", group="Software depot"),
    Option("ops-auth-source", TEXT, "LOCAL or the name of an identity provider (default LOCAL).", group="Software depot",
           placeholder="LOCAL"),
    Option("ops-user", TEXT, "VCF Operations user.", group="Software depot"),
    Option("ops-user-password-file", SECRET, "VCF Operations password.", group="Software depot"),
    Option("api-token-endpoint-url", TEXT, "API token endpoint URL.", group="Software depot"),
    Option("api-token-file", SECRET, "API token.", group="Software depot"),
)

BIN_FILTERS = (
    Option("sku", ENUM, "Product SKU.", choices=("VCF", "VVF"), group="Filters"),
    Option("vcf-version", VERSION, "a.b, a.b.c, a.b.c.d or a range start..end.", group="Filters", placeholder="9.1.0"),
    Option("type", ENUM, "Binary type.", short="-t", choices=("INSTALL", "UPGRADE"), group="Filters"),
    Option("automated-install", FLAG, "Only binaries required by the VCF Installer.", group="Filters"),
    Option("component", ENUM, "Single component.", choices=BINARY_COMPONENTS, group="Filters"),
    Option("component-version", TEXT, "Specific component version.", group="Filters"),
    Option("lifecycle-managed-by", ENUM, "Lifecycle manager.", choices=LCM, group="Filters"),
    Option("patches-only", FLAG, "Only patch versions.", group="Filters"),
    Option("upgrades-only", FLAG, "Only upgrade versions.", group="Filters"),
    Option("id", TEXT, "Bundle ID or comma-separated list of IDs.", group="Filters"),
    Option("download-spec-file", PATH, "Download spec produced by create-download-spec.", group="Filters"),
    Option("latest", ENUM, "9.1.1+: only latest versions (default true). Choose false for all versions.",
           choices=("true", "false"), group="Filters"),
)

ART_FILTERS = (
    Option("sku", ENUM, "Product SKU.", choices=("VCF", "VVF"), group="Filters"),
    Option("vcf-version", VERSION, "a.b, a.b.c, a.b.c.d or a range start..end.", group="Filters", placeholder="9.1.0"),
    Option("category", ENUM, "Artifact category.", choices=ARTIFACT_CATEGORIES, group="Filters"),
    Option("component", ENUM, "Artifact component.", choices=ARTIFACT_COMPONENTS, group="Filters"),
    Option("component-version", TEXT, "Specific component version.", group="Filters"),
    Option("id", TEXT, "Bundle ID or comma-separated list of IDs.", group="Filters"),
)

_BF = frozenset(o.name for o in BIN_FILTERS)
_AF = frozenset(o.name for o in ART_FILTERS)


def _c(key, help, *opts, **kw) -> Command:
    flat: list[Option] = []
    for o in opts:
        flat.extend(o if isinstance(o, tuple) else (o,))
    return Command(key=key, help=help, options=tuple(flat), **kw)


_COMMANDS = [
    # ---- binaries
    _c("binaries list", "List available VCF binaries (component, version, release date, size, type).",
       AUTH_DL, BIN_FILTERS, PROXY, needs_filter=True, filter_names=_BF),
    _c("binaries download", "Download VCF binaries + metadata into the depot store (additive).",
       DEPOT_STORE, AUTH_DL, BIN_FILTERS, PROXY, needs_filter=True, long_running=True, filter_names=_BF),
    _c("binaries upload", "Upload downloaded binaries + metadata to SDDC Manager / VCF Installer.",
       DEPOT_STORE, SDDC, BIN_FILTERS, long_running=True, filter_names=_BF),
    _c("binaries cleanup", "Remove unwanted/obsolete binaries from the local depot store.",
       DEPOT_STORE, BIN_FILTERS, long_running=True, needs_filter=True, filter_names=_BF),
    _c("binaries create-download-spec", "Generate a download spec from planned upgrades of workload domains.",
       Option("domain-name", TEXT, "Workload domain name(s), comma separated. Empty = all domains.", group="Spec"),
       Option("download-spec-dir", PATH, "Directory where the spec file is written.", required=True, group="Spec"),
       SDDC),
    _c("binaries export", "Archive downloaded binaries + metadata into a tar file.",
       DEPOT_STORE, DEPOT_FILE_REQ, BIN_FILTERS, long_running=True, filter_names=_BF),
    # ---- artifacts (9.1.1+)
    _c("artifacts list", "List workload component artifacts (Supervisor, VKS, VCF services...).",
       AUTH_CODE, ART_FILTERS, PROXY, needs_filter=True, since="9.1.1", filter_names=_AF),
    _c("artifacts download", "Download workload component artifacts.",
       DEPOT_STORE, AUTH_CODE, ART_FILTERS, PROXY, needs_filter=True, long_running=True, since="9.1.1",
       filter_names=_AF),
    _c("artifacts cleanup", "Remove obsolete artifacts from the local depot store.",
       DEPOT_STORE, Option("force-delete-shared", FLAG, "Delete shared artifacts without warning.", group="Depot"),
       ART_FILTERS, long_running=True, since="9.1.1", filter_names=_AF),
    _c("artifacts export", "Export downloaded artifacts into a tar file.",
       DEPOT_STORE, DEPOT_FILE_REQ, ART_FILTERS, long_running=True, since="9.1.1", filter_names=_AF),
    # ---- metadata
    _c("metadata download", "Download all metadata (release manifest, product catalog, vSAN HCL, compatibility).",
       DEPOT_STORE, AUTH_DL, PROXY, long_running=True),
    _c("metadata upload", "Upload downloaded metadata to SDDC Manager.", DEPOT_STORE, SDDC, long_running=True),
    _c("metadata export", "Archive downloaded metadata into a tar file.", DEPOT_STORE, DEPOT_FILE_REQ,
       long_running=True),
    # ---- releases
    _c("releases list", "List VCF releases; with a version, list the products in that release.",
       AUTH_DL, Option("vcf-version", VERSION, "Release version.", group="Filters"), PROXY),
    # ---- esx
    _c("esx download", "Download ESX binaries + metadata (replaces UMDS). Activation code only.",
       DEPOT_STORE, FORCE_CLEAN, AUTH_CODE, PROXY, long_running=True),
    _c("esx export", "Export ESX binaries + metadata into a tar file.", DEPOT_STORE, DEPOT_FILE_REQ, long_running=True),
    _c("esx import", "Import existing ESX offline bundles or patch-store archives.",
       DEPOT_STORE, Option("offline-bundle", PATH, "Offline bundle zip to import.", short="-F", group="Import"),
       Option("import-store", PATH, "Source patch store XML to import.", short="-S", group="Import"),
       long_running=True),
    _c("esx metadata", "Download ESX metadata (incl. VVS bundle).", DEPOT_STORE, FORCE_CLEAN, AUTH_CODE, PROXY,
       long_running=True),
    _c("esx configuration", "View/modify ESX depot sources and enabled host platforms.",
       Option("get", FLAG, "Show current ESX download configuration.", short="-G", group="ESX configuration"),
       Option("add-url", TEXT, "Add custom/third-party depot index.xml URL.", group="ESX configuration"),
       Option("remove-url", TEXT, "Remove custom depot URL.", group="ESX configuration"),
       Option("enable-host", MULTI, "Host platforms to enable.", short="-E", group="ESX configuration"),
       Option("disable-host", MULTI, "Host platforms to disable.", short="-D", group="ESX configuration")),
    # ---- depot (software depot in VCF Operations)
    _c("depot binaries upload", "Upload binaries + metadata to the software depot.",
       DEPOT_STORE_OPT, DEPOT_FILE, FORCE_RESTART, OPS_AUTH, BIN_FILTERS, long_running=True, filter_names=_BF),
    _c("depot binaries cleanup", "Remove obsolete binaries from the software depot.",
       FORCE_RESTART, OPS_AUTH, BIN_FILTERS, long_running=True, filter_names=_BF),
    _c("depot binaries list", "List binaries in the software depot.", OPS_AUTH, BIN_FILTERS, needs_filter=True,
       filter_names=_BF),
    _c("depot metadata upload", "Upload metadata to the software depot.",
       DEPOT_STORE_OPT, DEPOT_FILE, FORCE_RESTART, OPS_AUTH, long_running=True),
    _c("depot esx upload", "Upload ESX binaries + metadata to the software depot.",
       DEPOT_STORE_OPT, DEPOT_FILE, FORCE_RESTART, OPS_AUTH, long_running=True),
    _c("depot artifacts upload", "Upload artifacts to the software depot.",
       DEPOT_STORE_OPT, DEPOT_FILE, FORCE_RESTART, OPS_AUTH, ART_FILTERS, long_running=True, filter_names=_AF),
    _c("depot artifacts list", "List artifacts in the software depot.", OPS_AUTH, ART_FILTERS, needs_filter=True,
       filter_names=_AF),
    _c("depot artifacts cleanup", "Remove obsolete artifacts from the software depot.",
       FORCE_RESTART, Option("force-delete-shared", FLAG, "Delete shared artifacts without consent prompt.",
                             group="Depot"), OPS_AUTH, ART_FILTERS, long_running=True, filter_names=_AF),
    # ---- configuration
    _c("configuration generate", "Generate the software depot ID to register in the VCF Business Services console.",
       fixed_args=("--software-depot-id",)),
]

# CEIP may be passed to any command; the tool persists the choice.
CATALOG: dict[str, Command] = {}
for _cmd in _COMMANDS:
    if _cmd.key != "configuration generate":
        _cmd = Command(key=_cmd.key, help=_cmd.help, options=_cmd.options + (CEIP,), fixed_args=_cmd.fixed_args,
                       needs_filter=_cmd.needs_filter, long_running=_cmd.long_running, since=_cmd.since,
                       filter_names=_cmd.filter_names)
    CATALOG[_cmd.key] = _cmd


def get_command(key: str) -> Command:
    try:
        return CATALOG[key]
    except KeyError as exc:  # pragma: no cover - defensive
        raise KeyError(f"unknown command {key!r}") from exc


def catalog_dict() -> dict:
    groups: dict[str, list] = {}
    for cmd in CATALOG.values():
        groups.setdefault(cmd.path[0], []).append(cmd.to_dict())
    return groups

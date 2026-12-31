"""Tests for turning GUI form values into a safe vcf-download-tool argv."""
import pytest

from app.vcfdt.builder import BuildError, build_command
from app.vcfdt.catalog import CATALOG, get_command


def test_catalog_covers_every_documented_command():
    expected = {
        "binaries list", "binaries download", "binaries upload", "binaries cleanup",
        "binaries create-download-spec", "binaries export",
        "artifacts list", "artifacts download", "artifacts cleanup", "artifacts export",
        "metadata download", "metadata upload", "metadata export",
        "releases list",
        "esx download", "esx export", "esx import", "esx metadata", "esx configuration",
        "depot binaries upload", "depot binaries cleanup", "depot binaries list",
        "depot metadata upload", "depot esx upload",
        "depot artifacts upload", "depot artifacts list", "depot artifacts cleanup",
        "configuration generate",
    }
    assert expected <= set(CATALOG)


def test_binaries_list_builds_filters_in_order():
    built = build_command(get_command("binaries list"), {
        "sku": "VCF", "vcf-version": "9.1.0", "type": "INSTALL", "automated-install": True,
    }, secret_dir="/s")
    assert built.argv == ["binaries", "list", "--sku", "VCF", "--vcf-version", "9.1.0",
                          "--type", "INSTALL", "--automated-install"]
    assert built.secret_files == {}


def test_secret_value_goes_to_file_not_argv():
    built = build_command(get_command("binaries list"), {
        "depot-download-activation-code-file": "ABC-SECRET-123", "sku": "VCF",
    }, secret_dir="/home/u/.vcf-wizzard/jobs/j1/secrets")
    path = "/home/u/.vcf-wizzard/jobs/j1/secrets/depot-download-activation-code-file.txt"
    assert "ABC-SECRET-123" not in " ".join(built.argv)
    assert built.argv[built.argv.index("--depot-download-activation-code-file") + 1] == path
    assert built.secret_files == {path: "ABC-SECRET-123\n"}


def test_enum_rejects_unknown_value():
    with pytest.raises(BuildError):
        build_command(get_command("binaries list"), {"sku": "VCF; rm -rf /"}, secret_dir="/s")


def test_version_format_is_validated():
    build_command(get_command("binaries list"), {"vcf-version": "9.0..9.1.0.0"}, secret_dir="/s")
    with pytest.raises(BuildError):
        build_command(get_command("binaries list"), {"vcf-version": "nine"}, secret_dir="/s")


def test_list_requires_at_least_one_filter():
    with pytest.raises(BuildError, match="filter"):
        build_command(get_command("binaries list"), {}, secret_dir="/s")


def test_unknown_option_rejected():
    with pytest.raises(BuildError):
        build_command(get_command("binaries list"), {"sku": "VCF", "evil": "x"}, secret_dir="/s")


def test_false_flags_and_empty_values_are_omitted():
    built = build_command(get_command("binaries list"), {
        "sku": "VVF", "patches-only": False, "component": "", "latest": "",
    }, secret_dir="/s")
    assert built.argv == ["binaries", "list", "--sku", "VVF"]


def test_latest_false_is_passed_as_value():
    built = build_command(get_command("binaries list"), {"sku": "VCF", "latest": "false"}, secret_dir="/s")
    assert built.argv[-2:] == ["--latest", "false"]


def test_multi_value_option_repeats_flag():
    built = build_command(get_command("esx configuration"), {
        "disable-host": ["embeddedEsx-6.7-INTL", "esxio-9.1-INTL"]}, secret_dir="/s")
    assert built.argv == ["esx", "configuration", "--disable-host", "embeddedEsx-6.7-INTL",
                          "--disable-host", "esxio-9.1-INTL"]


def test_newlines_rejected_in_values():
    with pytest.raises(BuildError):
        build_command(get_command("binaries download"), {
            "sku": "VCF", "depot-store": "/data\n/etc"}, secret_dir="/s")


def test_required_option_enforced():
    with pytest.raises(BuildError, match="depot-store"):
        build_command(get_command("binaries download"), {"sku": "VCF"}, secret_dir="/s")


def test_configuration_generate_depot_id():
    built = build_command(get_command("configuration generate"), {}, secret_dir="/s")
    assert built.argv == ["configuration", "generate", "--software-depot-id"]


def test_extra_raw_args_are_tokenised_safely():
    built = build_command(get_command("releases list"), {"vcf-version": "9.1", "_extra": "--foo 'a b'"},
                          secret_dir="/s")
    assert built.argv[-2:] == ["--foo", "a b"]


def test_redacted_display_hides_secret_paths_content():
    built = build_command(get_command("binaries upload"), {
        "depot-store": "/depot", "sddc-manager-fqdn": "sddc.lab", "sddc-manager-user": "admin@local",
        "sddc-manager-user-password-file": "P@ss"}, secret_dir="/s")
    assert "P@ss" not in built.display
    assert "vcf-download-tool binaries upload" in built.display

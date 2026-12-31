
# VCF Download Tool General Options

 Use 

VCF download tool

 general options to display help, check the tool version, and manage your Customer Experience Improvement Program (CEIP) participation and proxy server settings. 

24 NOV | VCF 9.1.2 GA. For detailed dependencies and instructions on how to upgrade or patch, see VCF 9.1.2 Release Notes.

17 DEC | New patches for 9.1.2 components are now available. 

VCF Download Tool General Options

VCF download tool

 general options to display help, check the tool version, and manage your Customer Experience Improvement Program (CEIP) participation and proxy server settings.

Help Options

| Option | Description |
| --- | --- |
| -h, --help | Displays all available VCF download tool commands and top-level options. |
| binaries -h, binaries --help | Displays the options and filters available for downloading, listing, exporting, and cleaning up VCF component binaries. |
| depot -h, depot --help | Displays the commands available for uploading, listing, and removing artifacts and binaries in a connected software depot. |
| metadata -h, metadata --help | Displays the options available for downloading and managing VCF component metadata. |
| releases -h, releases --help | Displays the options available for listing and filtering VCF release information. |
| esx -h, esx --help | Displays the options available for downloading and managing ESX binaries and depot configurations. |
| artifacts -h, artifacts --help | Starting with VCF Dowload Tool 9.1.1 and later, this option displays the options and filters available for downloading, listing, exporting, and cleaning up workload component artifacts in a local depot store. |

Version Option

| Option | Description |
| --- | --- |
| -v, --version | Displays the version of the VCF download tool. |

Customer Experience Improvement Program (CEIP) Option

VCF download tool

 supports the Broadcom Customer Experience Improvement Program (CEIP), which collects product usage data to improve the customer experience. You can activate or deactivate CEIP participation at any time. For more information, see Customer Experience Improvement Program.

| Option | Description |
| --- | --- |
| --ceip ENABLE or --ceip DISABLE | Enables or disables participation in CEIP. The first time you run VCF download tool, you are prompted to choose whether to participate. The tool saves your selection as the default for future runs. To change your selection, specify this option again with a different value. |

If the machine, where 

 is installed, can access the Internet only by using a proxy server, use the following options when using the 

binaries

, 

metadata

, 

releases

, and 

esx

 tool commands. The 

depot

 command cannot use the proxy filter. Staring with 

 9.1.1 and later, you can use these options with the 

artifacts

 command.

Proxy Server Options

| Option | Description |
| --- | --- |
| --proxy-server, -s | Enter the FQDN and port number of the proxy server that VCF download tool uses to access the Internet. Use the format FQDN:port. The proxy server must be reachable from the machine where the tool is running. For example: --proxyServer proxy.example.com:3128. |
| --proxy-https | Specifies that the proxy server uses HTTPS connections. To use this option, add the proxy certificate to the JRE default trust store of VCF download tool. The exact path to the /cacerts folder depends on the directory where you extracted the VCF download tool tar file. For example: Unix /opt/obtu/jre/lin64/bin/keytool -importcert -file ca-bundle.crt -keystore /jre/lin64/lib/security/cacerts Windows /opt/obtu/jre/lin64/bin/keytool -importcert -file ca-bundle.crt -keystore /jre/win32/lib/security/cacerts |
| --proxy-user, -r | Enter the username required to authenticate with the proxy server. Use this option when the proxy server requires authentication. For example, --proxy-user username. |
| --proxy-user-password-file | Enter the path to a text file containing the password for the user specified in --proxy-user. The file must contain only the password on a single line. For example, --proxyPasswordFile path/to/password.txt. |

These filter options can be applied to the following 

 commands:

Downloading Binaries

Listing Binaries

Cleaning up Binaries

Binaries Export

Depot Binaries Upload

Depot Binaries Cleanup

Filter Options

| Option | Description |
| --- | --- |
| --automated-install | Filters the operation to binaries required by the VCF Installer. |
| --component component | Filters the operation to binaries for a specified component. Replace component with one of the values in the component values table below. Component values Component Description DEPOT_SERVICE software depot ESX_HOST ESX HCX VCF Operations HCX NSX_T_MANAGER NSX SDDC_MANAGER_VCF SDDC Manager TELEMETRY_ACCEPTOR Telemetry VCF_CONSUMPTION_CLI VCF Consumption CLI VCF_CONSUMPTION_CLI_PLUGINS VCF Consumption CLI Plugins VCF_FLEET_LCM fleet lifecycle VCF_LICENSE_SERVER license server VCF_OBSERVABILITY_DATA_PLATFORM real-time metrics VCF_OPS_CLOUD_PROXY cloud proxy VCF_SALT Salt server VCF_SALT_RAAS Salt RaaS VCF_SDDC_LCM SDDC lifecycle VCF_SERVICE_VCD_MIGRATION_BACKEND migration service engine VCFDT VCF download tool VCFMS_METRICS_STORE real-time metrics store VCENTER vCenter VIDB identity broker VMRC VMware Remote Console VMTOOLS VMware Tools VRA VCF Automation VRLI log management VRNI VCF Operations for networks VRO VCF Operations orchestrator VROPS VCF Operations VRSLCM Operations fleet management (VCF 9.0 only) VSP vSphere Supervisor Platform VSAN_ESA_WITNESS vSAN ESA Witness VSAN_FILE_SERVICES vSAN File Services VSAN_OSA_WITNESS vSAN OSA Witness For more information, see Components in VCF and vSphere Foundation. |
| --component-version ComponentVersion | Filters the operation to binaries for a specific component version. Replace ComponentVersion with the version number to filter by. |
| --lifecycle-managed-by lcm | Filters the operation to binaries whose lifecycle is managed by the specified component. Replace lcm with one of the following values: SDDC_MANAGER_VCF (SDDC Manager) VRSLCM (VCF Operations fleet management, 9.0 only) VCF_FLEET_LCM (Fleet Lifecycle) SELF (Self-managed) |
| --patches-only | Filters the operation to binaries for patch versions of components only. |
| --sku sku | Filters the operation to binaries for the specified product SKU. Replace sku with VCF for VMware Cloud Foundation or VVF for VMware vSphere Foundation. |
| -t type or --type type | Filters the operation to binaries of the specified type. Replace type with INSTALL for installation binaries or UPGRADE for upgrade binaries. |
| --upgrades-only | Filters the operation to binaries for upgrade versions of components only. |
| --vcf-version version[..[end version]] | Filters the operation to binaries for a specific VCF version or version range. You can use the following formats: Downloads / Lists / Cleans up / Exports binaries for a specific version version of VMware Cloud Foundation, or for a range of versions . You can enter the version string in the following formats: a.b: For example, if you enter 9.0, the tool downloads the binaries for 9.0.0.0 and any 9.0.x binaries. a.b.c: For example, if you enter 9.0.1, the tool downloads all 9.0.1.x binaries. a.b.c.d: For example, if you enter 9.0.1.0, the tool only downloads 9.0.1.0 binaries. For a version range, specify start_version..end_version. The tool includes binaries for both the start and end versions. |
| --id bundleIds | Filters the operation to one or more specific binaries by bundle ID. Replace bundleIds with a single bundle ID or a comma-separated list of bundle IDs. |
| --download-spec-file downloadSpecFile | Filters the download to only the binaries required for a specific planned upgrade. Replace downloadSpecFile with the path to the download specification file generated by the create-download-spec command. |
| --latest | In VCF download tool 9.1.1 and later, filters the operation to only the latest available versions of the binaries (such as the latest Express Patches for required components). This behavior is enabled by default. To override this and include all available versions, specify the --latest false filter option. |

Last Updated December 23, 2026

Copyright © 2005-2026 Broadcom. All Rights Reserved. The term “Broadcom” refers to Broadcom Inc. and/or its subsidiaries.
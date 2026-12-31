
# VCF Download Tool Binaries Commands and Options

 Use the 

VCF download tool

 commands to download, upload, list, clean up, and export VCF installation, upgrade, and patch binaries. 

24 NOV | VCF 9.1.2 GA. For detailed dependencies and instructions on how to upgrade or patch, see VCF 9.1.2 Release Notes.

17 DEC | New patches for 9.1.2 components are now available. 

VCF Download Tool Binaries Commands and Options

VCF download tool

binaries

 commands to download, upload, list, clean up, and export VCF installation, upgrade, and patch binaries.

Binaries Commands

| Command | Description |
| --- | --- |
| download | Downloads VCF binaries and metadata, including the unified release manifest, product version catalog, vSAN HCL, and compatibility data. At least one filter option is required. When you run the command multiple times against the same output directory, the tool adds newly downloaded binaries to the existing content without overwriting it. |
| upload | Uploads downloaded binaries and metadata to software depot. |
| list | Lists all available VCF binaries. At least one filter option is required. For each binary, the command displays the component name, version number, release date, size, and type. Use this command to identify relevant binaries before downloading. |
| cleanup | Removes unwanted or obsolete binaries from the local depot store while retaining binaries you still need. Run this command on a machine where you have already downloaded binaries. |
| create-download-spec | Generates a download specification file based on the planned upgrades for a specific workload domain. Use the generated file as input to the download command with --download-spec-file to download only the binaries required for the planned upgrade. |
| export | Archives locally downloaded binaries and metadata into a tar file for transfer to another system. |

With VCF 9.1.1 and later, to reduce storage requirements, for example, when there are multiple express patches for a VCF component version, only the latest patch for each component is downloaded. To download all the patches, you can add the 

--latest 

false

 filter option. This option default to true and is applicable to the 

download

, and 

 commands.

Binaries Download Options

You can run several download commands with the same 

depotStore

 and the result collects the binaries. 

Depot Directory Options for Downloading Binaries

| Option | Description |
| --- | --- |
| -d depotStore or --depot-store depotStore | Replace depotStore with the path to the directory where VCF download tool stores downloaded binaries and metadata. This directory is the local repository for all downloaded artifacts and must maintain the required directory structure. |

Depot Authentication Options for Downloading Binaries

| Option | Description |
| --- | --- |
| --depot-download-token-file depotDownloadTokenFile | Replace depotDownloadTokenFile with the path to text file containing single line with depot activation code. Activation code can be generated at the Broadcom download portal and used for authentication. |
| --depot-download-activation-code-file /path/to/activation-code.txt | Replace /path/to/activation-code.txt with the path to a text file containing your activation code on a single line. Generate an activation code in the VCF Business Services console. |

Filter Options for Downloading Binaries

| For filter options, see Filter Options. |
| --- |
| For proxy settings, see Proxy Server Options. |

Binaries Upload Options

| Option | Description |
| --- | --- |
| -d depotStore or --depot-store depotStore | Replace depotStore with the path to the directory where the VCF download tool stores downloaded binaries and metadata. |
| -f sddcManagerFqdn or --sddc-manager-fqdn sddcManagerFqdn | Replace sddcManagerFqdn with the FQDN of the SDDC Manager instance. VCF download tool uses this address to connect to SDDC Manager. |
| -u sddcManagerUsername or --sddc-manager-user sddcManagerUsername | Replace sddcManagerUsername with the username for connecting to SDDC Manager. |
| --sddc-manager-user-password-file sddcManagerPasswordFile | Replace sddcManagerPasswordFile path to a text file containing the password for the user specified in --sddc-manager-user. The file must contain only the password on a single line. If you do not provide this file, the tool prompts you to enter the password interactively. |

Binaries List Options

Depot Authentication Options for Listing Binaries

| Option | Description |
| --- | --- |
| --depot-download-token-file depotDownloadTokenFile | Replace depotDownloadTokenFile with the path to text file containing single line with depot activation code. Activation code can be generated at the Broadcom download portal and used for authentication. |
| --depot-download-activation-code-file /path/to/activation-code.txt | Replace /path/to/activation-code.txt with the path to a text file containing your activation code on a single line. Generate an activation code in the VCF Business Services console. |

Filter Options for Listing Binaries

| For filter options, see Filter Options. |
| --- |
| For proxy settings, see Proxy Server Options. |

Binaries Cleanup Options

Depot Options for Cleaning up Binaries

| Option | Description |
| --- | --- |
| -d depotStore or --depot-store depotStore | Replace depotStore with the path to the directory where VCF download tool stores downloaded binaries and metadata. |

Filter Options for Cleaning up Binaries

| For filter options, see Filter Options. |
| --- |

Binaries Download Specification File Options

| Option | Description |
| --- | --- |
| --domain-name domainNames | Replace domainNames with a workload domain name or a comma-separated list of workload domain names for which to generate the download specification. If you do not specify a domain name, the tool fetches all available domains. |
| --download-spec-dir downloadSpecFile | Replace downloadSpecFile with the path to the directory where the tool saves the download specification file generated by the create-download-spec command. |
| -f sddcManagerFqdn or --sddc-manager-fqdn sddcManagerFqdn | Replace sddcManagerFqdn with the FQDN of the SDDC Manager instance. VCF download tool uses this address to connect to SDDC Manager. |
| -u sddcManagerUsername or --sddc-manager-user sddcManagerUsername | Replace sddcManagerUsername with the username for connecting to SDDC Manager. |
| --sddc-manager-user-password-file sddcManagerPasswordFile | Replace sddcManagerPasswordFile path to a text file containing the password for the user specified in --sddc-manager-user. The file must contain only the password on a single line. If you do not provide this file, the tool prompts you to enter the password interactively. |

Binaries Export Options

| Option | Description |
| --- | --- |
| -d depotStore or --depot-store depotStore | Replace depotStore with the path to the directory where VCF download tool stores downloaded binaries and metadata. |
| --depot-file depotFile | Replace depotFile with the path to a tar archive containing the depot contents to upload. |

Filter Options for Binaries Export

| For filter options, see Filter Options. |
| --- |

Copyright © 2005-2026 Broadcom. All Rights Reserved. The term “Broadcom” refers to Broadcom Inc. and/or its subsidiaries.
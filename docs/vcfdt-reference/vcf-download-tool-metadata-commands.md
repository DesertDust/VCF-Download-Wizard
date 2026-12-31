
# VCF Download Tool Metadata Commands and Options

Use the VCF Download Tool metadata commands to download and upload the metadata files (unified release manifest, product version catalog, vSAN HCL, and compatibility data) for VMware Cloud Foundation binaries.

# VCF Download Tool Metadata Commands and Options

Use the VCF Download Tool metadata commands to download and upload the metadata files (unified release manifest, product version catalog, vSAN HCL, and compatibility data) for VMware Cloud Foundation binaries.

## Metadata Commands

| Command | Description |
| --- | --- |
| download | Downloads all the metadata required by software depot in a single operation. It automatically retrieves all relevant metadata files, without requiring you to manually specify which files are needed. The download command does not include ESX metadata. |
| upload | Uploads all the downloaded metadata to software depot . Before uploading, you must transfer the downloaded metadata to software depot . |
| export | Archives locally downloaded metadata into a tar file, facilitating content transfer between systems. |

## Metadata Download Options

If the computer with Internet access can only access the Internet using a proxy server, use the following options when downloading metadata. For proxy settings, see Proxy Server Options.

Depot Directory Options for Storing Metadata

| Option | Description |
| --- | --- |
| -d depotStore or --depot-store depotStore | Replace depotStore with the directory where all binaries and metadata downloaded by the VCF Download Tool are stored. This directory serves as the local repository for all downloaded artifacts, maintaining the necessary structure for easy access and management. |

Depot Authentication Options for Downloading Metadata

| Option | Description |
| --- | --- |
| --depot-download-token-file depotDownloadTokenFile | Replace depotDownloadTokenFile with the path to text file containing single line with depot activation code. Activation code can be generated at the Broadcom download portal and used for authentication. |
| --depot-download-activation-code-file /path/to/activation-code.txt | Replace /path/to/activation-code.txt with the path to a text file containing single line with your activation code. You can generate an activation code in the VCF Business Services console. |

## Metadata Upload Options

| Option | Description |
| --- | --- |
| --depot-store depotStore or -d depotStore | Replace depotStore with the directory where all binaries and metadata downloaded by the VCF Download Tool are stored. |
| -f sddcManagerFqdn or --sddc-manager-fqdn sddcManagerFqdn | Replace sddcManagerFqdn with the Fully Qualified Domain Name (FQDN) of the SDDC Manager. This is the address that the VCF Download Tool will use to connect to the SDDC Manager instance. |
| -u sddcManagerUsername or --sddc-manager-user sddcManagerUsername | Replace sddcManagerUsername with the user name for connecting to the SDDC Manager. |
| --sddc-manager-user-password-file sddcManagerPasswordFile | Replace sddcManagerPasswordFile with the path to a text file containing the password for the provided --sddc-manager-user . The password should be on a single line within the file. If this file is not provided, you are prompted to manually enter the password during execution. |

## Metadata Export Options

| Option | Description |
| --- | --- |
| --depot-store depotStore or -d depotStore | Replace depotStore with the directory where all binaries and metadata downloaded by the VCF Download Tool are stored. |
| --depot-file depotFilePath or -d depotFilePath | Replace depotFilePath with the absolute path to the depot metadata archive in tar format. |

VCF Download Tool Command Reference Information

PREVIOUS

VCF Download Tool Software Depot Management Options

NEXT

VCF Download Tool Releases Commands


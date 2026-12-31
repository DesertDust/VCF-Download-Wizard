
# VCF Download Tool Artifacts Commands

 Starting with VCF Dowload Tool 9.1.1 and later, you can use the 

artifacts

 commands to list, download, export, and clean up workload component artifact binaries in a local depot store on a machine with access to the Internet. 

24 NOV | VCF 9.1.2 GA. For detailed dependencies and instructions on how to upgrade or patch, see VCF 9.1.2 Release Notes.

17 DEC | New patches for 9.1.2 components are now available. 

VCF Download Tool Artifacts Commands

Starting with VCF Dowload Tool 9.1.1 and later, you can use the 

 commands to list, download, export, and clean up workload component artifact binaries in a local depot store on a machine with access to the Internet.

Artifacts Commands

Artifacts are the binary files, OCI images, and associated metadata that is required to install, upgrade, and manage VCF services such as Supervisor, VKS, and VCF Consumption CLI. Unlike the 

binaries

 commands, which download VCF core and management component binaries, the 

 commands target workload component artifacts - the software packages that run on top of the VCF platform.

You use the 

 commands to download, list, clean up, and export these files to a local depot store for use in air-gapped environments.

| Command | Description |
| --- | --- |
| download | Downloads all workload component artifacts and their associated metadata. At least one filter option is required. The command supports filtering to narrow the selection of artifacts based on the intended operation. When you run the command multiple times against the same output directory, the tool adds newly downloaded artifacts to the existing content without overwriting it. |
| list | Lists all available workload component artifacts. At least one filter option is required. For each artifact, the command displays the component name, version number, size, and type. Use this command to identify relevant artifacts before downloading. |
| cleanup | Removes unwanted or obsolete workload component artifacts from the local depot store while retaining the artifacts you still need. Run this command on a machine where you have already downloaded artifacts. |
| export | Exports locally downloaded workload component artifacts into a tar file for transfer to another system. |

Artifacts Download Options

Depot Directory Options for Downloading Artifacts

| Option | Description |
| --- | --- |
| -d depotStore or --depot-store depotStore | Replace depotStore with the path to the directory where VCF download tool stores downloaded binaries and metadata. This directory is the local repository for all downloaded artifacts and must maintain the required directory structure. |
| For proxy settings, see Proxy Server Options. | |

Depot Authentication Options for Downloading Artifacts

| Option | Description |
| --- | --- |
| --depot-download-activation-code-file /path/to/activation-code.txt | Replace /path/to/activation-code.txt with the path to a text file containing your activation code on a single line. Generate an activation code in the VCF Business Services console. |

 For proxy settings, see Proxy Server Options. 

Filter Options for Artifacts

| Option | Description |
| --- | --- |
| --category categoryType | The category type for which to download artifacts bundles. Replace categoryType with SUPERVISOR, VKS, SUPERVISOR_SERVICE, VCF_CLI, or VCF_SERVICE. |
| --component component | Component type for which to download artifacts. Replace component with one of the following values. Some of the components contain OCI images, which are downloaded as TAR files. Component value Artifact name SUPERVISOR Supervisor SUPERVISOR_SERVICE_VKS vSphere Kubernetes Service SUPERVISOR_SERVICE_LCI Local Consumption Interface SUPERVISOR_SERVICE_ARGOCD Argo CD Supervisor Service SUPERVISOR_SERVICE_CONTOUR Contour Supervisor Service SUPERVISOR_SERVICE_SUPERVISOR_MANAGEMENT_PROXY Supervisor Management Proxy SUPERVISOR_SERVICE_METRICS_AGGREGATOR Metrics Aggregator SUPERVISOR_SERVICE_CA_CLUSTERISSUER CA Cluster Issuer SUPERVISOR_SERVICE_EXTDNS External DNS Supervisor Service SUPERVISOR_SERVICE_HARBOR Harbor (Supervisor) SUPERVISOR_SERVICE_NATIVE_OBJECT_STORE Native Object Store VKR vSphere Kubernetes Release VKS_STANDARD_PACKAGES VKS Standard Packages VKSM_EXTENSIONS VKSM Extensions VCF_SERVICE_ARGOCD Argo CD VCF_SERVICE_HARBOR Harbor VCF_SERVICE_SECRET_STORE Secret Store Service VCF_SERVICE_METRICS_AGGREGATOR Metrics Aggregator VCF_SERVICE_DATA_SERVICES Data Services VCF_SERVICE_PROTECTION_AND_RECOVERY Protection and Recovery VCF_SERVICE_VKSM_AUTO_ATTACH VKSM Auto Attach VCF_SERVICE_CONFIGURATION Configuration Service VCF_SERVICE_ENCRYPTION_MANAGEMENT Encryption Management VCF_SERVICE_VSAN_BACKEND vSAN Backend VCF_SERVICE_NATIVE_OBJECT_STORE Native Object Store VCF_CONSUMPTION_CLI VCF Consumption CLI VCF_CONSUMPTION_CLI_PLUGINS VCF Consumption CLI Plugins |
| --component-version ComponentVersion | Filters the operation to binaries for a specific component version. Replace ComponentVersion with the version number to filter by. |
| --sku sku | Filters the operation to binaries for the specified product SKU. Replace sku with VCF for VMware Cloud Foundation or VVF for VMware vSphere Foundation. |
| --vcf-version version[..[end version]] | Filters the operation to binaries for a specific VCF version or version range. You can use the following formats: Downloads / Lists / Cleans up/ Exports binaries for a specific version version of VMware Cloud Foundation, or for a range of versions . You can enter the version string in the following formats: a.b: For example, if you enter 9.0, the tool downloads the binaries for 9.0.0.0 and any 9.0.x binaries. a.b.c: For example, if you enter 9.0.1, the tool downloads all 9.0.1.x binaries. a.b.c.d: For example, if you enter 9.0.1.0, the tool only downloads 9.0.1.0 binaries. For a version range, specify start_version..end_version. The tool includes binaries for both the start and end versions. |
| --id bundleIds | Filters the operation to one or more specific binaries by bundle ID. Replace bundleIds with a single bundle ID or a comma-separated list of bundle IDs. |

Artifacts List Options

Depot Authentication Options for Listing Artifacts

| Option | Description |
| --- | --- |
| --depot-download-activation-code-file /path/to/activation-code.txt | Replace /path/to/activation-code.txt with the path to a text file containing your activation code on a single line. Generate an activation code in the VCF Business Services console. |

Filter Options for Listing Artifacts

| For filter options, see Filter Options for Downloading Artifacts. |
| --- |
| For proxy settings, see Proxy Server Options. |

Artifacts Cleanup Options

Depot Options for Cleaning up Artifacts

| Option | Description |
| --- | --- |
| -d depotStore or --depot-store depotStore | Replace depotStore with the path to the directory where VCF download tool stores downloaded binaries and metadata. This directory is the local repository for all downloaded artifacts and must maintain the required directory structure. |
| --force-delete-shared | Force delete shared artifacts without warning. |

Filter Options for Cleaning up Artifacts

| For filter options, see Filter Options for Downloading Artifacts. |
| --- |

| Option | Description |
| --- | --- |
| -d depotStore or --depot-store depotStore | Replace depotStore with the path to the directory where VCF download tool stores downloaded binaries and metadata. This directory is the local repository for all downloaded artifacts and must maintain the required directory structure. |
| --depot-file depotFile | Replace depotFile with the depot contents archived in tar format. |

Filter Options for Artifacts Export

| For filter options, see Filter Options for Downloading Artifacts. |
| --- |

Last Updated December 23, 2026

Copyright © 2005-2026 Broadcom. All Rights Reserved. The term “Broadcom” refers to Broadcom Inc. and/or its subsidiaries.
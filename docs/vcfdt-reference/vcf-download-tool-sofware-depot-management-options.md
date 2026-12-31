TechDocs
Login
|
Register
Home
VMware Cloud Foundation 9.1.x
...
VCF Download Tool Software Depot Management Options
VCF Download Tool Software Depot Management Options
Use the VCF download tool depot commands to upload binaries and metadata to software depot, list available content, and clean up obsolete binaries from software depot.
 Download PDF
24 NOV | VCF 9.1.2 GA. For detailed dependencies and instructions on how to upgrade or patch, see VCF 9.1.2 Release Notes.

17 DEC | New patches for 9.1.2 components are now available.

Depot Commands
COMMAND
	
DESCRIPTION


binaries
	
Manages binary files in software depot. Supports upload, cleanup, and list subcommands.


metadata
	
Manages metadata files in software depot. Supports upload subcommands.


esx
	
Manages ESX binary and metadata files in software depot. Supports upload subcommands.


artifacts
	
Manages workload component metadata and artifacts binaries in software depot.
Depot Binaries Options
COMMAND
	
DESCRIPTION


upload
	
Uploads metadata and binaries to software depot. Provide either a tar archive of binaries using --depot-file, or a depot store path with --depot-store together with filter options to select which binaries to upload.


cleanup
	
Removes unwanted or obsolete binaries from software depot while retaining the binaries you still need. Run this command on a machine that already has binaries downloaded to the depot store.


list
	
Lists all binaries available in software depot. At least one filter option is required. For each binary, the command displays the component name, version number, release date, size, and type. Use this command to assess software depot contents before downloading or uploading.
Depot Binaries Authentication Options for upload, cleanup, and list Commands
OPTION
	
DESCRIPTION


--ops-fqdn opsFqdn
	
Replace opsFqdn with the FQDN of the VCF Operations instance. VCF download tool uses this address to authenticate and obtain access tokens for software depot API calls.


--ops-auth-source opsAuthSource
	
Replace opsAuthSource with the authentication source for the VCF Operations username and password. Use LOCAL for a VCF Operations local account, or enter the name of an identity provider configured in VCF Operations. Defaults to LOCAL if not specified.


--ops-user opsUser
	
Replace opsUser with the username for authenticating with VCF Operations or a VCF Operations integrated identity provider. This user must have the permissions required to access software depot resources.


--ops-user-password-file opsUserPasswordFile
	
Replace opsUserPasswordFile the path to a text file containing the password for the user specified in --ops-user. The file must contain only the password on a single line.


--api-token-endpoint-url apiTokenEndpointUrl
	
Replace apiTokenEndpointUrl with the API token endpoint URL for fetching the access token used to authenticate software depot API calls.


--api-token-file apiTokenFile
	
Replace apiTokenFile with the path to a text file containing the API token for authentication. The file must contain only the token on a single line.
Depot Binaries Upload Options
OPTION
	
DESCRIPTION


-d depotStore or --depot-store depotStore
	
Replace depotStore with the path to the directory where VCF download tool stores downloaded binaries and metadata.


--depot-file depotFile
	
Replace depotFile with the path to a tar archive containing the depot contents to upload.


-f or --force
	
Force restart upload from the beginning, discarding any existing progress.


--depot-fqdn depotFqdn
	
Replace depotFqdn with the FQDN of the software depot instance. VCF download tool uses this address to connect to software depot.
Depot Binaries Upload Filter Options
For filter options, see Filter Options.
Depot Binaries Cleanup Options
OPTION
	
DESCRIPTION


-f or --force
	
Force restart cleanup from the beginning, discarding any existing progress.


--depot-fqdn depotFqdn
	
Replace depotFqdn with the FQDN of the software depot instance. VCF download tool uses this address to connect to software depot.
Depot Binaries Cleanup Filter Options
For filter options, see Filter Options.
Depot Binaries List Options
OPTION
	
DESCRIPTION


--depot-fqdn depotFqdn
	
Replace depotFqdn with the FQDN of the software depot instance. VCF download tool uses this address to connect to software depot.
Depot Binaries List Filter Options
For filter options, see Filter Options.
Depot Metadata Options
COMMAND
	
DESCRIPTION


upload
	
Upload the metadata and binaries to software depot. Either provide a depot file containing archived binaries, or provide a depot store path where binaries and metadata are present and bundle filters to create and upload the necessary binaries.
Depot Metadata Upload Options
OPTION
	
DESCRIPTION


-d depotStore or --depot-store depotStore
	
Replace depotStore with the path to the directory whereVCF download tool stores downloaded binaries and metadata. This directory is the local repository for all downloaded artifacts and must maintain the required directory structure.


--depot-file depotFile
	
Replace depotFile with the path to a tar archive containing the depot contents to upload.


-f or --force
	
Force restart upload from the beginning, discarding any existing progress.


--depot-fqdn depotFqdn
	
Replace depotFqdn with the FQDN of the software depot instance. VCF download tool uses this address to connect to software depot.
Depot Metadata Upload Authentication Options
OPTION
	
DESCRIPTION


--ops-fqdn opsFqdn
	
Replace opsFqdn with the FQDN of the VCF Operations instance. VCF download tool uses this address to authenticate and obtain access tokens for software depot API calls.


--ops-auth-source opsAuthSource
	
Replace opsAuthSource with the authentication source for the VCF Operations username and password. Use LOCAL for a VCF Operations local account, or enter the name of an identity provider configured in VCF Operations. Defaults to LOCAL if not specified.


--ops-user opsUser
	
Replace opsUser with the username for authenticating with VCF Operations or a VCF Operations integrated identity provider. This user must have the permissions required to access software depot resources.


--ops-user-password-file opsUserPasswordFile
	
Replace opsUserPasswordFile the path to a text file containing the password for the user specified in --ops-user. The file must contain only the password on a single line.


--api-token-endpoint-url apiTokenEndpointUrl
	
Replace apiTokenEndpointUrl with the API token endpoint URL for fetching the access token used to authenticate software depot API calls.


--api-token-file apiTokenFile
	
Replace apiTokenFile with the path to a text file containing the API token for authentication. The file must contain only the token on a single line.
Depot ESX Options
COMMAND
	
DESCRIPTION


upload
	
Uploads ESX metadata and binaries to software depot. Provide either a tar archive of binaries using --depot-file, or a depot store path with --depot-store together with filter options to select which ESX binaries to upload.
Depot ESX Upload Options
OPTION
	
DESCRIPTION


-d depotStore or --depot-store depotStore
	
Replace depotStore with the path to the directory where VCF download tool stores downloaded binaries and metadata. This directory is the local repository for all downloaded artifacts and must maintain the required directory structure.


--depot-file depotFile
	
Replace depotFile with the path to a tar archive containing the depot contents to upload.


-f or --force
	
Force restart upload from the beginning, discarding any existing progress.


--depot-fqdn depotFqdn
	
Replace depotFqdn with the FQDN of the software depot instance. VCF download tool uses this address to connect to software depot.
Depot ESX Upload Authentication Options
OPTION
	
DESCRIPTION


--ops-fqdn opsFqdn
	
Replace opsFqdn with the FQDN of the VCF Operations instance. VCF download tool uses this address to authenticate and obtain access tokens for software depot API calls.


--ops-auth-source opsAuthSource
	
Replace opsAuthSource with the authentication source for the VCF Operations username and password. Use LOCAL for a VCF Operations local account, or enter the name of an identity provider configured in VCF Operations. Defaults to LOCAL if not specified.


--ops-user opsUser
	
Replace opsUser with the username for authenticating with VCF Operations or a VCF Operations integrated identity provider. This user must have the permissions required to access software depot resources.


--ops-user-password-file opsUserPasswordFile
	
Replace opsUserPasswordFile the path to a text file containing the password for the user specified in --ops-user. The file must contain only the password on a single line.


--api-token-endpoint-url apiTokenEndpointUrl
	
Replace apiTokenEndpointUrl with the API token endpoint URL for fetching the access token used to authenticate software depot API calls.


--api-token-file apiTokenFile
	
Replace apiTokenFile with the path to a text file containing the API token for authentication. The file must contain only the token on a single line.
Depot Artifacts Options
COMMAND
	
DESCRIPTION


upload
	
Uploads metadata and artifacts to software depot. Provide either a tar archive of binaries using --depot-file, or a depot store path with --depot-store together with filter options to select which binaries to upload.


list
	
Lists all metadata and artifacts available in software depot. At least one filter option is required. For each binary, the command displays the component name, version number, release date, size, and type. Use this command to assess software depot contents before downloading or uploading.


cleanup
	
Removes unwanted or obsolete metadata and artifacts from software depot. Run this command on a machine that already has metadata and binaries downloaded to the depot store.
Depot Artifacts Upload Options
OPTION
	
DESCRIPTION


-d depotStore or --depot-store depotStore
	
Replace depotStore with the path to the directory where VCF download tool stores downloaded binaries and metadata.


--depot-file depotFile
	
Replace depotFile with the path to a tar archive containing the depot contents to upload.


-f or --force
	
Force restart upload from the beginning, discarding any existing progress.


--depot-fqdn depotFqdn
	
Replace depotFqdn with the FQDN of the software depot instance. VCF download tool uses this address to connect to software depot.
Depot Artifacts Authentication Options for upload, list, and cleanup Commands
OPTION
	
DESCRIPTION


--ops-fqdn opsFqdn
	
Replace opsFqdn with the FQDN of the VCF Operations instance. VCF download tool uses this address to authenticate and obtain access tokens for software depot API calls.


--ops-auth-source opsAuthSource
	
Replace opsAuthSource with the authentication source for the VCF Operations username and password. Use LOCAL for a VCF Operations local account, or enter the name of an identity provider configured in VCF Operations. Defaults to LOCAL if not specified.


--ops-user opsUser
	
Replace opsUser with the username for authenticating with VCF Operations or a VCF Operations integrated identity provider. This user must have the permissions required to access software depot resources.


--ops-user-password-file opsUserPasswordFile
	
Replace opsUserPasswordFile the path to a text file containing the password for the user specified in --ops-user. The file must contain only the password on a single line.


--api-token-endpoint-url apiTokenEndpointUrl
	
Replace apiTokenEndpointUrl with the API token endpoint URL for fetching the access token used to authenticate software depot API calls.


--api-token-file apiTokenFile
	
Replace apiTokenFile with the path to a text file containing the API token for authentication. The file must contain only the token on a single line.
Depot Aritifacts Upload Filter Options
For filter options, see Filter Options for Artifacts.
Depot Artifacts List Options
OPTION
	
DESCRIPTION


--depot-fqdn depotFqdn
	
Replace depotFqdn with the FQDN of the software depot instance. VCF download tool uses this address to connect to software depot.
Depot Artifacts List Filter Options
For filter options, see Filter Options for Artifacts.
Depot Artifacts Cleanup Options
OPTION
	
DESCRIPTION


-f or --force
	
Force restart cleanup from the beginning, discarding any existing progress.


--force-delete-shared
	
Force delete all selected shared artifacts without asking for consent.


--depot-fqdn depotFqdn
	
Replace depotFqdn with the FQDN of the software depot instance. VCF download tool uses this address to connect to software depot.
Depot Artifacts Cleanup Filter Options
For filter options, see Filter Options for Artifacts.
PREVIOUS
VCF Download Tool Binaries Commands and Options
NEXT
VCF Download Tool Metadata Commands and Options
Was this page helpful?
Documentation Feedback

Last Updated December 23, 2026

Other Product Support Resources
Support
Support Portal
Product Communities
Knowledge Base
Learning
Brocade Education
Mainframe Software Education
Software Education
VMware Learning
Need more help?
Virtual Agent
Advanced Support
Contact Us
Products
Solutions
Support and Services
Company
How To Buy
Copyright © 2005-2027 Broadcom. All Rights Reserved. The term “Broadcom” refers to Broadcom Inc. and/or its subsidiaries.
Accessibility
Privacy
Site Map
Supplier Responsibility
Terms of Use
Topics
Cookies
Broadcom and our partners use technology, including cookies to, among other things, operate the site, analyze site usage, view and retain your site interactions, improve your experience and help us advertise. Click “Cookie Settings” to manage your privacy choices. By continuing to use our site, you agree to these data practices as described in our Cookie Notice
Cookies Settings
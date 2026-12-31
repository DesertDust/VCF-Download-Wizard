TechDocs
Login
|
Register
Home
VMware Cloud Foundation 9.1.x
...
VCF Download Tool ESX Commands
VCF Download Tool ESX Commands
Use the VCF download tool esx commands to download and manage ESX binaries and metadata. Use the downloaded data to create vSphere Lifecycle Manager images in the vSphere Client.
 Download PDF
24 NOV | VCF 9.1.2 GA. For detailed dependencies and instructions on how to upgrade or patch, see VCF 9.1.2 Release Notes.

17 DEC | New patches for 9.1.2 components are now available.

ESX Commands
The esx commands replace the functionality previously provided by Update Manager Download Service (UMDS).
COMMAND	DESCRIPTION

download
	
Downloads ESX binaries and metadata from the configured depot sources.


export
	
Exports downloaded ESX binaries and metadata into a tar file for transfer to another system.


import
	
Imports existing ESX offline bundles or patch store archives into the local depot store.


metadata
	
Downloads ESX metadata, including the VVS bundle, from the configured depot sources.


configuration
	
Manages ESX download configuration, including depot source URLs and enabled host platforms.
ESX Download Options
Depot Directory Options for Downloading ESX Binaries
OPTION
	
DESCRIPTION


-d depotStore or --depot-store depotStore
	
Replace depotStore with the path to the directory where VCF download tool stores downloaded binaries and metadata. This directory is the local repository for all downloaded artifacts and must maintain the required directory structure.


-f or --force
	
Cleans up existing content in the depot store before downloading from the configured sources.


For proxy settings, see Proxy Server Options.
Depot Authentication Options for Downloading ESX Binaries
OPTION
	
DESCRIPTION


--depot-download-activation-code-file /path/to/activation-code.txt
	
Replace /path/to/activation-code.txt with the path to a text file containing your activation code on a single line. Generate an activation code in the VCF Business Services console.
ESX Export Options
OPTION
	
DESCRIPTION


-d depotStore or --depot-store depotStore
	
Replace depotStore with the path to the directory where VCF download tool stores downloaded ESX binaries and metadata.


--depot-file depotFile
	
Replace depotFile with the path to a tar archive containing the depot contents to upload.
ESX Import Options
You can use this option to import any existing ESX bundles you have.
OPTION
	
DESCRIPTION


-d depotStore or --depot-store depotStore
	
Replace depotStore with the absolute path to the offline zip bundle file to import.
ESX Import Options for Depot Configuration
OPTION
	
DESCRIPTION


-F offlineBundle or --offline-bundle offlineBundle
	
Replace offlineBundle with the absolute path to the offline zip bundle file for import operation.


-S importStore or --import-store importStore
	
Replace importStore with the absolute path to the XML file of the source patch store to import.
ESX Metadata Options
OPTION
	
DESCRIPTION


-d depotStore or --depot-store depotStore
	
Replace depotStore with the path to the directory where VCF download tool stores downloaded binaries and metadata. This directory is the local repository for all downloaded artifacts and must maintain the required directory structure.


-f or --force
	
Option to clean up existing content and then download from the specified sources.


For proxy settings, see Proxy Server Options.
Depot Authentication Options for Downloading ESX Metadata
OPTION
	
DESCRIPTION


--depot-download-activation-code-file /path/to/activation-code.txt
	
Replace /path/to/activation-code.txt with the path to a text file containing your activation code on a single line. Generate an activation code in the VCF Business Services console.
ESX Configuration Options
OPTION
	
DESCRIPTION


--add-url depotUrlToAdd
	
Replace depotUrlToAdd with the URL of a custom or third-party online depot source to add to the ESX download configuration.


-D hostPlatformsToDisable or --disable-host hostPlatformsToDisable
	
Replace hostPlatformsToDisable with a comma-separated list of host platform identifiers to disable. Disabled platforms are excluded from download and export operations.


-E or --enable-host hostPlatformsToEnable
	
Replace hostPlatformsToDisable with a comma-separated list of host platform identifiers to enable. Enabled platforms are included in download and export operations.


-G or --get
	
Displays the current ESX download configuration, including configured depot source URLs and enabled host platforms.


--remove-url depotUrlToRemove
	
Replace depotUrlToRemove with the URL of a custom or third-party online depot source to remove from the ESX download configuration.
PREVIOUS
VCF Download Tool Releases Commands
NEXT
VCF Download Tool Artifacts Commands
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
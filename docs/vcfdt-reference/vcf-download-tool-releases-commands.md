TechDocs
Login
|
Register
Home
VMware Cloud Foundation 9.1.x
...
VCF Download Tool Releases Commands
VCF Download Tool Releases Commands
Use the VCF download tool releases commands to view a list of available VCF releases and the product details for each release.
 Download PDF
24 NOV | VCF 9.1.2 GA. For detailed dependencies and instructions on how to upgrade or patch, see VCF 9.1.2 Release Notes.

17 DEC | New patches for 9.1.2 components are now available.

Releases Commands
COMMAND	DESCRIPTION
list	
Lists all available VCF releases. When you run the command without specifying a version, it returns all available releases. When you specify a version, it returns the products included in that release. The command supports filtering with --vcf-version.
Releases Options
If the machine with Internet access can only access the Internet using a proxy server, use the following options when listing releases:
Depot Authentication Options for Release Commands
OPTION
	
DESCRIPTION


--depot-download-token-file depotDownloadTokenFile
	
Replace depotDownloadTokenFile with the path to text file containing single line with depot activation code. Activation code can be generated at the Broadcom download portal and used for authentication.


--depot-download-activation-code-file /path/to/activation-code.txt
	
Replace /path/to/activation-code.txt with the path to a text file containing your activation code on a single line. Generate an activation code in the VCF Business Services console.
Filter Options for Release Commands
OPTION	DESCRIPTION
--vcf-version version	
Filters the results to a specific VCF version. Replace version with the version number to display the products included in that release. If you do not specify a version, the command returns all available VCF versions.


For proxy settings, see Proxy Server Options.
PREVIOUS
VCF Download Tool Metadata Commands and Options
NEXT
VCF Download Tool ESX Commands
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
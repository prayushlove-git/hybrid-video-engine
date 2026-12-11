# Open-Access Archives Tool (`tools/open_access_archives`)

Unified catalog and search CLI for 10 open-access archival and museum image/media libraries:
Wikimedia Commons, Europeana, Internet Archive, Library of Congress, Smithsonian Open Access, Rijksmuseum, The Met, New York Public Library, NASA Image Library, and National Gallery of Art.

## Usage
```powershell
# List all 10 archives
python tools/open_access_archives/archive_tool.py --list

# Search a no-key archive (e.g. nasa, met, wikimedia, internet_archive, loc, nga)
python tools/open_access_archives/archive_tool.py --source nasa --query "apollo 11" --limit 3
```

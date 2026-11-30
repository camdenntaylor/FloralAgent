# Portfolio inputs

Keep reviewed photos and a CSV together under the ignored data/portfolio/ directory. The florist supplies the captions and confirms which photos can be shown as past work. A caption like “Loose asymmetric centerpiece with open spacing, peach roses and trailing greenery” gives the search model visual style details.

```csv
filename,caption,arrangement_type,colors,flowers
example.jpg,"Loose asymmetric centerpiece with open spacing",centerpiece,peach|green,rose|eucalyptus
```

This is an illustrative row. The [CLI stub](ingest.py) specifies the import arguments. Ticket A covers implementation and validation in the [build checklist](../docs/BUILD_CHECKLIST.md).

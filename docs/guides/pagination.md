# Pagination

Lists use cursor pagination, newest first:

```json
{ "next": "https://…/api/v1/memberships/?cursor=cD0yMDI2…", "previous": null, "results": [ … ] }
```

Follow `next` until it is `null`. Don't build cursors yourself. `page_size` sets the
page size (default 50, maximum 200). Cursors stay correct when rows are added while
you page through.

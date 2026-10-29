# The keyboard gold set

Photos of keyboards with answers checked by eye, the measure of every change in this part.
Never used for training.

## An entry in gold.json

```json
{
  "id": "short-kebab-id",
  "photo": "photos/short-kebab-id.jpg",
  "background": "plain | busy",
  "view": "top | angled | side",
  "tags": [],
  "source": "the page the photo came from",
  "license": "CC BY 4.0",
  "credit": "the author, as the licence asks",
  "fixes": [],
  "review": "date: what was checked, by whom"
}
```

Add the answers the reader will be scored on as the part takes shape (e.g. the layout, the
number of keys, the case's outline), with how each was measured.

## Making an entry

1. Find an openly licensed photo (Wikimedia Commons first; Openverse, museum open access).
   Check the licence on its page; record source, licence and credit.
2. Save it to `photos/<id>.jpg` with `magick <in> -auto-orient -strip -resize 1280x1920> -quality 90`
   (no EXIF or GPS in git, never HEIC).
3. Make the mask with a teacher, then check it on a review sheet; fix what is wrong and record
   the fix in `fixes` and the check in `review`.

The main set (`keyboards`) holds ordinary photos; the hard cases go in `wide`, scored apart.

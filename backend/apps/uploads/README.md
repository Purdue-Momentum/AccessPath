## File Upload Paths
### POST `/api/v1/uploads/classes/<uuid:class_id>/files/`

Who can call it: a logged-in, active member (professor or TA) of that class.
The lecture must belong to the same class.

| Status | When |
|---|---|
| 201 | Files stored and queued for convert + extract, then the pipeline |
| 400 | `lecture_id` or `files` missing, or `lecture_id` is not a valid id |
| 403 | Not logged in, not a member of the class, or missing CSRF token |
| 404 | Lecture not found in this class |

#### Example (local)
Auth is a Django session cookie, so log in first and send the CSRF token on the upload.
```
# 1. Log in and save the session + csrftoken cookies
curl -c cookies.txt -H "Content-Type: application/json" \
  -d '{"email":"prof@demo.edu","password":"demo-password-123"}' \
  http://localhost:8000/api/v1/auth/login

# 2. Upload (repeat -F "files=@..." for several files)
curl -X POST -b cookies.txt \
  -H "X-CSRFToken: $(awk '$6=="csrftoken"{print $7}' cookies.txt)" \
  -H "Referer: http://localhost:8000/" \
  -F "lecture_id=f88a75b6-2fbd-4bd7-9902-06fb8b4a853f" \
  -F "files=@first/path/to/file.pdf" \
  -F "files=@second/path/to/file.pdf" \
  "http://localhost:8000/api/v1/uploads/classes/c4c0361a-2076-4e32-ad7d-db93ceb59b21/files/"
```
#### Sample Response (201)
```
{
  "results": [
    {
      "id": "6239c7cd-dd1f-450e-a70b-443064933cd7",
      "filename": "lecture_slides.pdf",
      "s3_key": "classes/c4c0361a-2076-4e32-ad7d-db93ceb59b21/uploads/f88a75b6-2fbd-4bd7-9902-06fb8b4a853f/lecture_slides.pdf"
    },
    {
      "id": "ff3457f3-39e9-4504-b7ff-47cc1b39cd1b",
      "filename": "diagram.png",
      "s3_key": "classes/c4c0361a-2076-4e32-ad7d-db93ceb59b21/uploads/44fdafdc-bb1d-4f08-a392-a583a5cc3ed7/diagram.png"
    }
  ]
}
```
## TODO
- Observe https://python-pptx.readthedocs.io/en/latest/api/enum/MsoShapeType.html?highlight=mso_shape_type and handle additional types for powerpoints
- Handle transformation within groups for powerpoints

## Notes
- Name is passed in to urlpatterns to ensure that reverse can be used in unit test independently of path
- Pages will be 1-indexed
- All coordinates in assets are given as points (72 pts / inch)
- Images reuse the same source file in s3 for the asset (and thus have a different naming convention)
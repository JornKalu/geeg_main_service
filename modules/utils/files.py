from fastapi import UploadFile
from base64 import b64decode
import cloudinary
import cloudinary.uploader
import cloudinary.api
from settings.config import load_env_config

config = load_env_config()

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_IMAGE_CONTENT_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp", "image/gif"}

cloudinary.config(
    cloud_name=config['cloudinary_cloud_name'],
    api_key=config['cloudinary_api_key'],
    api_secret=config['cloudinary_api_secret'],
    secure=True
)

def upload_request_file_to_cloudinary(file: UploadFile):
    try:
        if file is None:
            return {
                'status': False,
                'message': 'File cannot be empty',
                'data': None,
            }
        if file.content_type and file.content_type.lower() not in ALLOWED_IMAGE_CONTENT_TYPES:
            return {
                'status': False,
                'message': 'Unsupported file type. Allowed types: jpeg, png, webp, gif',
                'data': None,
            }
        file.file.seek(0, 2)
        size = file.file.tell()
        file.file.seek(0)
        if size > MAX_UPLOAD_BYTES:
            return {
                'status': False,
                'message': 'File exceeds maximum allowed size of 5MB',
                'data': None,
            }
        upload_result = cloudinary.uploader.upload(
            file.file,
            folder="geeg",
            quality="auto:best",
        )
        uploaded_url = upload_result['secure_url']
        public_id = upload_result['public_id']
        return {
            'status': True,
            'message': 'Success',
            'data': {
                'uploaded_url': uploaded_url,
                'public_id': public_id,
            }
        }
    except Exception as e:
        return {
            'status': False,
            'message': f"Error uploading file to Cloudinary: {str(e)}",
            'data': None
        }


def upload_base64_to_cloudinary(base64_string: str = None):
    try:
        if not base64_string:
            return {
                'status': False,
                'message': 'Image data cannot be empty',
                'data': None,
            }
        if "base64," in base64_string:
            base64_string = base64_string.split("base64,", 1)[1]
        image_bytes = b64decode(base64_string)
        if len(image_bytes) > MAX_UPLOAD_BYTES:
            return {
                'status': False,
                'message': 'Image exceeds maximum allowed size of 5MB',
                'data': None,
            }
        upload_result = cloudinary.uploader.upload(
            image_bytes,
            resource_type="image",
            folder="geeg",
        )
        uploaded_url = upload_result['secure_url']
        public_id = upload_result['public_id']
        return {
            'status': True,
            'message': 'Success',
            'data': {
                'uploaded_url': uploaded_url,
                'public_id': public_id,
            }
        }
    except Exception as e:
        return {
            'status': False,
            'message': f"Error uploading file to Cloudinary: {str(e)}",
            'data': None
        }
import cloudinary
import cloudinary.uploader
from fastapi import UploadFile

from app.config import settings

cloudinary.config(
    cloud_name=settings.cloudinary_cloud_name,
    api_key=settings.cloudinary_api_key,
    api_secret=settings.cloudinary_api_secret,
    secure=True,
)


async def upload_call_recording(file: UploadFile, user_id: str) -> dict:
    """
    Uploads an audio/video file to Cloudinary as a 'video' resource type
    (Cloudinary treats audio files under the video pipeline).
    Returns the public_id, secure_url, and duration.
    """
    contents = await file.read()

    result = cloudinary.uploader.upload(
        contents,
        resource_type="video",  # audio/video files both go through this pipeline
        folder=f"sales-call-analyzer/{user_id}",
        use_filename=True,
        unique_filename=True,
    )

    return {
        "public_id": result["public_id"],
        "url": result["secure_url"],
        "duration": result.get("duration"),
        "format": result.get("format"),
    }


async def upload_call_recording_from_url(url: str, user_id: str) -> dict:
    """
    Uploads an audio/video file to Cloudinary directly from a remote URL
    (e.g. a Zoom/Gong/Google Drive recording link). Cloudinary fetches the
    file server-side — no need to download it through our own backend first.
    """
    result = cloudinary.uploader.upload(
        url,
        resource_type="video",
        folder=f"sales-call-analyzer/{user_id}",
        use_filename=True,
        unique_filename=True,
    )

    return {
        "public_id": result["public_id"],
        "url": result["secure_url"],
        "duration": result.get("duration"),
        "format": result.get("format"),
    }


def get_download_url(public_id: str) -> str:
    """Generates a direct URL for downloading the raw audio for local processing."""
    return cloudinary.CloudinaryVideo(public_id).build_url(resource_type="video")

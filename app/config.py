from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str

    cloudinary_cloud_name: str
    cloudinary_api_key: str
    cloudinary_api_secret: str

    privy_app_id: str
    privy_app_secret: str
    privy_jwks_url: str

    gemini_api_key: str
    gemini_model: str = "gemini-3.5-flash"

    whisper_model_size: str = "large-v3"
    whisper_device: str = "cuda"
    whisper_compute_type: str = "float16"
    huggingface_token: str = ""

    env: str = "development"

    class Config:
        env_file = ".env"


settings = Settings()

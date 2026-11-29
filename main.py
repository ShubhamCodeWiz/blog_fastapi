from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import aiosqlite
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from PIL import Image, ImageOps, UnidentifiedImageError

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "blogs.db"
UPLOADS = BASE_DIR / "static" / "uploads"
MAX_IMAGE_SIZE = 2 * 1024 * 1024


class ImageTooLarge(ValueError):
    pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    UPLOADS.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS blogs (id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL)")
        async with db.execute("PRAGMA table_info(blogs)") as cursor:
            columns = await cursor.fetchall()
        if not any(column[1] == "image" for column in columns):
            await db.execute("ALTER TABLE blogs ADD COLUMN image TEXT")
        await db.commit()
    yield


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


async def get_blog(blog_id: int):
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT id, title, body, image FROM blogs WHERE id = ?", (blog_id,)) as cursor:
            blog = await cursor.fetchone()
    if blog is None:
        raise HTTPException(status_code=404, detail="Post not found")
    return blog


async def render_home(request: Request):
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT id, title, body, image FROM blogs ORDER BY id DESC") as cursor:
            blogs = await cursor.fetchall()
    return templates.TemplateResponse(request=request, name="blog.html", context={"blogs": blogs})


def render_create(request: Request, title: str = "", body: str = "", error: str = "", status_code: int = 200):
    return templates.TemplateResponse(request=request, name="create.html", context={"title": title, "body": body, "error": error}, status_code=status_code)


def convert_image(data: bytes) -> bytes:
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Please upload a JPG, PNG, or WebP image.")
            image = ImageOps.exif_transpose(image)
            image.thumbnail((1600, 1600))
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGBA" if "transparency" in image.info else "RGB")
            output = BytesIO()
            image.save(output, format="WEBP", quality=80, method=4)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("Please upload a valid JPG, PNG, or WebP image.") from exc


async def save_image(upload: UploadFile | None):
    if upload is None or not upload.filename:
        return None
    suffix = Path(upload.filename).suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise ValueError("Please upload a JPG, PNG, or WebP image.")
    data = await upload.read(MAX_IMAGE_SIZE + 1)
    if len(data) > MAX_IMAGE_SIZE:
        raise ImageTooLarge("Image must be 2 MB or smaller.")
    converted = await run_in_threadpool(convert_image, data)
    filename = f"{uuid4().hex}.webp"
    await run_in_threadpool((UPLOADS / filename).write_bytes, converted)
    return filename


async def remove_image(filename: str | None):
    if filename:
        await run_in_threadpool((UPLOADS / Path(filename).name).unlink, missing_ok=True)


@app.get("/")
async def home(request: Request):
    return await render_home(request)


@app.get("/login")
async def login(request: Request):
    return templates.TemplateResponse(request=request, name="login.html", context={})


@app.get("/blogs/new")
async def new_blog(request: Request):
    return render_create(request)


@app.post("/blogs")
async def create_blog(request: Request, title: str = Form(default=""), body: str = Form(default=""), image: UploadFile | None = File(default=None)):
    if not body.strip():
        return render_create(request, title, body, "Please enter both a title and a body.", 400)
    try:
        filename = await save_image(image)
    except ImageTooLarge as exc:
        return render_create(request, title, body, str(exc), 200)
    except ValueError as exc:
        return render_create(request, title, body, str(exc), 400)
    try:
        async with aiosqlite.connect(DATABASE) as db:
            await db.execute("INSERT INTO blogs (title, body, image) VALUES (?, ?, ?)", (title.strip(), body.strip(), filename))
            await db.commit()
    except Exception:
        await remove_image(filename)
        raise
    return RedirectResponse(url="/", status_code=303)


@app.get("/blogs/{blog_id}/edit")
async def edit_blog(request: Request, blog_id: int):
    blog = await get_blog(blog_id)
    return templates.TemplateResponse(request=request, name="edit.html", context={"blog": blog, "title": blog["title"], "body": blog["body"], "error": ""})


@app.post("/blogs/{blog_id}/edit")
async def update_blog(request: Request, blog_id: int, title: str = Form(default=""), body: str = Form(default=""), image: UploadFile | None = File(default=None), remove: bool = Form(default=False)):
    try:
        blog = await get_blog(blog_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(status_code=500, detail="Post not found") from exc
        raise
    error = "" if title.strip() and body.strip() else "Please enter both a title and a body."
    filename = None
    status_code = 400
    if not error:
        try:
            filename = await save_image(image)
        except ImageTooLarge as exc:
            error = str(exc)
            status_code = 200
        except ValueError as exc:
            error = str(exc)
    if error:
        return templates.TemplateResponse(request=request, name="edit.html", context={"blog": blog, "title": title, "body": body, "error": error}, status_code=status_code)
    new_image = filename or (None if remove else blog["image"])
    try:
        async with aiosqlite.connect(DATABASE) as db:
            await db.execute("UPDATE blogs SET title = ?, body = ?, image = ? WHERE id = ?", (title.strip(), body.strip(), new_image, blog_id))
            await db.commit()
    except Exception:
        await remove_image(filename)
        raise
    if filename or remove:
        await remove_image(blog["image"])
    return RedirectResponse(url="/", status_code=303)


@app.post("/blogs/{blog_id}/delete")
async def delete_blog(blog_id: int):
    blog = await get_blog(blog_id)
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute("DELETE FROM blogs WHERE id = ?", (blog_id,))
        await db.commit()
    await remove_image(blog["image"])
    return RedirectResponse(url="/", status_code=303)

"""Single-origin entry point for the Vercel HTTP container."""
from pathlib import Path, PurePosixPath

from starlette.exceptions import HTTPException
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles

from .main import app


class WorkspaceFiles(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or not path or path.split('/')[0] in ('api', 'assets') or PurePosixPath(path).suffix:
                raise

        headers = {'Referrer-Policy': 'no-referrer'} if path == 'mail/callback' else {}
        return FileResponse(Path(self.directory) / 'index.html', headers=headers, media_type='text/html')


app.mount('/', WorkspaceFiles(directory=Path(__file__).resolve().parents[1] / 'dist', html=True))

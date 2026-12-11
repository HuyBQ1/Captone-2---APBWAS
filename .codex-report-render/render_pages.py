from pypdfium2 import PdfDocument
from PIL import Image, ImageOps, ImageDraw
from pathlib import Path
pdf=PdfDocument('.codex-report-render/Bao-cao-tong-hop-du-an-APBWAS.pdf')
out=Path('.codex-report-render/pages'); out.mkdir(exist_ok=True)
thumbs=[]
for i,page in enumerate(pdf):
 im=page.render(scale=1.15).to_pil().convert('RGB'); im.save(out/f'page-{i+1:02}.png')
 thumb=im.copy(); thumb.thumbnail((306,396)); canvas=Image.new('RGB',(326,426),'white'); canvas.paste(thumb,((326-thumb.width)//2,20)); ImageDraw.Draw(canvas).text((12,4),f'Page {i+1}',fill='black'); thumbs.append(canvas)
cols=4; rows=(len(thumbs)+cols-1)//cols; sheet=Image.new('RGB',(cols*326,rows*426),(210,214,224))
for i,im in enumerate(thumbs): sheet.paste(im,((i%cols)*326,(i//cols)*426))
sheet.save('.codex-report-render/contact.png')
print('pages',len(pdf),'contact',Path('.codex-report-render/contact.png').resolve())

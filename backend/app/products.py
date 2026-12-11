"""Bounded, parameterized product reads; the model never supplies SQL or prices."""
import re
from sqlalchemy import select, func, or_
from .models import Product


def product_query(value):
    value=(value or '').strip().strip('?.!')
    value=re.sub(r'^(?:cho (?:tôi|mình) (?:biết|xem)\s+)?(?:giá (?:bán )?(?:của )?|tra cứu (?:sản phẩm |hàng hóa )?)', '', value, flags=re.I)
    value=re.sub(r'\s+(?:có giá|giá bán|giá là|giá bao nhiêu|bao nhiêu tiền|có giá là).*$','',value,flags=re.I)
    value=re.sub(r'\s+(?:là )?bao nhiêu$','',value,flags=re.I)
    value=re.sub(r'^(?:(?:sản phẩm|SKU|mã)\s+)+','',value,flags=re.I)
    return value.strip().strip('"\'“”')


def lookup_products(db,args):
    statement=matching_products(db,args)
    return product_result(db.scalars(statement.order_by(Product.name,Product.id).limit(21)).all())


def matching_products(db,args):
    query=product_query(args.get('query'))
    statement=select(Product).where(Product.active.is_(True))
    if args.get('product_id'):
        statement=statement.where(Product.id==args['product_id'])
    elif query:
        # Prefer an exact SKU/name; partial matches may legitimately be ambiguous.
        exact=or_(func.lower(Product.sku)==query.lower(),func.lower(Product.name)==query.lower())
        if db.scalar(select(Product.id).where(exact).limit(1)):
            return statement.where(exact)
        escaped=query.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
        pattern='%'+escaped+'%'
        statement=statement.where(or_(Product.name.ilike(pattern,escape='\\'),
                                      Product.sku.ilike(pattern,escape='\\'),
                                      Product.category.ilike(pattern,escape='\\')))
    return statement


def inventory_query(value):
    value=(value or '').strip().strip('?.!')
    # Planner models may return Vietnamese phrases with or without tone marks.
    # Match command words accent-insensitively, but slice the original string so
    # product names and SKUs retain their exact spelling for the database query.
    folded=[]
    positions=[]
    import unicodedata
    for index,char in enumerate(value):
        for part in unicodedata.normalize('NFD',char.lower()):
            if unicodedata.combining(part):
                continue
            folded.append('d' if part=='đ' else part)
            positions.append(index)
    text=''.join(folded)
    start=0
    prefix=re.compile(r'(?:(?:kiem tra|tra cuu|xem|cho toi|cho minh)(?: biet)?|ton kho|so luong|ma(?: san pham| sku)?(?=\s|:)\s*:?[ \t]*|cua|san pham|sku)\s*')
    while True:
        match=prefix.match(text,start)
        if not match:
            break
        start=match.end()
    tail=text[start:]
    suffix=re.search(r'\s+(?:ton kho|so luong|con hang|con lai|con)?\s*(?:bao nhieu|may)(?:\b.*)?$|\s+(?:ton kho|so luong|con hang)$',tail)
    end=start+suffix.start() if suffix else len(text)
    if start>=len(positions) or end<=start:
        return ''
    original_start=positions[start]
    original_end=positions[end-1]+1
    return value[original_start:original_end].strip()


def product_result(products):
    truncated=len(products)>20
    items=[{'id':p.id,'sku':p.sku,'name':p.name,'category':p.category,'price':int(p.price),'currency':'VND'} for p in products[:20]]
    if not items:
        summary='Không tìm thấy hàng hóa phù hợp trong dữ liệu được phép truy cập. Bạn hãy kiểm tra lại tên hoặc SKU sản phẩm.'
    elif len(items)==1:
        p=items[0]
        price=f"{p['price']:,}".replace(',','.')
        summary=f"{p['name']} (SKU: {p['sku']}) có giá bán **{price} ₫** theo dữ liệu hàng hóa hiện tại."
    else:
        summary=f"Tìm thấy {'hơn 20' if truncated else len(items)} sản phẩm phù hợp. Bạn có thể chỉ rõ tên hoặc SKU để xem giá một sản phẩm.\n\n"
        for p in items:
            price=f"{p['price']:,}".replace(',','.')
            summary+=f"- {p['name']} (SKU: {p['sku']}): **{price} ₫**\n"
        if truncated: summary+='\nChỉ hiển thị 20 sản phẩm đầu tiên; hãy thu hẹp tên hoặc danh mục.'
    return {'products':items,'truncated':truncated,'source':'products • Truy vấn SQL chỉ đọc, có tham số',
            'summary':summary}

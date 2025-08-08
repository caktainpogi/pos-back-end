\
        from fastapi import FastAPI, HTTPException, Depends
        from fastapi.middleware.cors import CORSMiddleware
        from pydantic import BaseModel
        from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, ForeignKey
        from sqlalchemy.ext.declarative import declarative_base
        from sqlalchemy.orm import sessionmaker, relationship
        from datetime import datetime
        import os
        import csv
        import io
        from fastapi.responses import StreamingResponse

        DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./pos.db")

        # If using sqlite on some hosts, need check_same_thread flag
        connect_args = {}
        if DATABASE_URL.startswith("sqlite"):
            connect_args = {"check_same_thread": False}

        engine = create_engine(DATABASE_URL, connect_args=connect_args)
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        Base = declarative_base()

        class Product(Base):
            __tablename__ = "products"
            id = Column(Integer, primary_key=True, index=True)
            sku = Column(String, index=True, nullable=True)
            name = Column(String, index=True)
            price = Column(Float)
            stock = Column(Integer, default=0)
            reorder_level = Column(Integer, default=5)

        class Sale(Base):
            __tablename__ = "sales"
            id = Column(Integer, primary_key=True, index=True)
            created_at = Column(DateTime, default=datetime.utcnow)
            total = Column(Float)
            payment_method = Column(String)
            cashier = Column(String, nullable=True)
            items = relationship("SaleItem", back_populates="sale")

        class SaleItem(Base):
            __tablename__ = "sale_items"
            id = Column(Integer, primary_key=True, index=True)
            sale_id = Column(Integer, ForeignKey("sales.id"))
            product_id = Column(Integer, ForeignKey("products.id"))
            qty = Column(Integer)
            price = Column(Float)
            sale = relationship("Sale", back_populates="items")

        Base.metadata.create_all(bind=engine)

        app = FastAPI(title="SariSari POS Backend (MVP)")

        # Allow CORS so Streamlit frontend or phone can access it
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

        # Pydantic schemas
        class ProductCreate(BaseModel):
            name: str
            price: float
            stock: int = 0
            sku: str | None = None
            reorder_level: int = 5

        class ProductOut(BaseModel):
            id: int
            name: str
            price: float
            stock: int
            sku: str | None = None
            reorder_level: int

            class Config:
                orm_mode = True

        class SaleItemIn(BaseModel):
            product_id: int
            qty: int

        class SaleCreate(BaseModel):
            items: list[SaleItemIn]
            payment_method: str = "cash"
            cashier: str | None = None

        # Dependency: DB session
        def get_db():
            db = SessionLocal()
            try:
                yield db
            finally:
                db.close()

        @app.get("/products", response_model=list[ProductOut])
        def list_products(db=Depends(get_db)):
            return db.query(Product).order_by(Product.id).all()

        @app.post("/products", response_model=ProductOut)
        def add_product(p: ProductCreate, db=Depends(get_db)):
            prod = Product(name=p.name, price=p.price, stock=p.stock, sku=p.sku, reorder_level=p.reorder_level)
            db.add(prod)
            db.commit()
            db.refresh(prod)
            return prod

        @app.put("/products/{product_id}", response_model=ProductOut)
        def update_product(product_id: int, p: ProductCreate, db=Depends(get_db)):
            prod = db.query(Product).filter(Product.id == product_id).first()
            if not prod:
                raise HTTPException(status_code=404, detail="Product not found")
            prod.name = p.name
            prod.price = p.price
            prod.stock = p.stock
            prod.sku = p.sku
            prod.reorder_level = p.reorder_level
            db.commit()
            db.refresh(prod)
            return prod

        @app.delete("/products/{product_id}")
        def delete_product(product_id: int, db=Depends(get_db)):
            prod = db.query(Product).filter(Product.id == product_id).first()
            if not prod:
                raise HTTPException(status_code=404, detail="Product not found")
            db.delete(prod)
            db.commit()
            return {"deleted": True}

        @app.post("/sales")
        def create_sale(s: SaleCreate, db=Depends(get_db)):
            total = 0.0
            sale = Sale(total=0.0, payment_method=s.payment_method, cashier=s.cashier)
            db.add(sale)
            db.flush()  # get sale.id
            for it in s.items:
                product = db.query(Product).filter(Product.id == it.product_id).first()
                if not product:
                    db.rollback()
                    raise HTTPException(status_code=404, detail=f"Product {it.product_id} not found")
                if product.stock < it.qty:
                    db.rollback()
                    raise HTTPException(status_code=400, detail=f"Not enough stock for {product.name}")
                line_total = float(product.price) * int(it.qty)
                total += line_total
                product.stock -= it.qty
                sale_item = SaleItem(sale_id=sale.id, product_id=product.id, qty=it.qty, price=product.price)
                db.add(sale_item)
            sale.total = total
            db.commit()
            db.refresh(sale)
            return {"sale_id": sale.id, "total": total}

        @app.get("/reports/daily")
        def daily_report(date: str | None = None, db=Depends(get_db)):
            from datetime import datetime, timedelta
            if not date:
                date_obj = datetime.utcnow().date()
            else:
                date_obj = datetime.strptime(date, "%Y-%m-%d").date()
            start = datetime.combine(date_obj, datetime.min.time())
            end = datetime.combine(date_obj, datetime.max.time())
            sales = db.query(Sale).filter(Sale.created_at >= start, Sale.created_at <= end).all()
            total = sum([s.total for s in sales])
            count = len(sales)
            return {"date": str(date_obj), "total": total, "count": count}

        @app.get("/export/sales")
        def export_sales(date: str | None = None, db=Depends(get_db)):
            # Exports CSV of sales for given date (YYYY-MM-DD). If not provided, use today.
            from datetime import datetime
            if not date:
                date_obj = datetime.utcnow().date()
            else:
                date_obj = datetime.strptime(date, "%Y-%m-%d").date()
            start = datetime.combine(date_obj, datetime.min.time())
            end = datetime.combine(date_obj, datetime.max.time())
            sales = db.query(Sale).filter(Sale.created_at >= start, Sale.created_at <= end).all()

            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(["sale_id", "created_at", "total", "payment_method", "cashier", "item_product_id", "item_qty", "item_price"])
            for s in sales:
                for it in s.items:
                    writer.writerow([s.id, s.created_at.isoformat(), s.total, s.payment_method, s.cashier, it.product_id, it.qty, it.price])
            output.seek(0)
            return StreamingResponse(output, media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=sales_{date_obj}.csv"})

from fastapi import APIRouter, HTTPException, Depends, Query, status
from typing import List, Optional
from datetime import date, timedelta

from models import BookCreate, BookResponse, BookUpdate, BorrowRequest, BookDetailResponse, Genre

router = APIRouter()

from main import books_db, borrow_records, get_next_id, book_to_response

# ---------- GET /books ----------
@router.get("/books", response_model=List[BookResponse])
async def get_books(
    genre: Optional[Genre] = Query(None, description="Фильтр по жанру"),
    author: Optional[str] = Query(None, description="Фильтр по автору"),
    available_only: bool = Query(False, description="Только доступные книги"),
    skip: int = Query(0, ge=0, description="Количество книг для пропуска"),
    limit: int = Query(100, ge=1, le=1000, description="Лимит книг на странице")
):
    filtered_books = []
    
    for book_id, book_data in books_db.items():
        passes = True
        
        # Фильтр по жанру
        if genre:
            if book_data["genre"] != genre:
                passes = False
        
        # Фильтр по автору
        if author and passes:
            if author.lower() not in book_data["author"].lower():
                passes = False
        
        # Фильтр по доступности
        if available_only and passes:
            if not book_data.get("available", True):
                passes = False
        
        if passes:
            filtered_books.append(book_to_response(book_id, book_data))
    
    # Пагинация
    paginated = filtered_books[skip : skip + limit]
    return paginated

# ---------- GET /books/{book_id} ----------
@router.get("/books/{book_id}", response_model=BookDetailResponse)
async def get_book(book_id: int):
    # Проверяем существование книги
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Книга не найдена")
    
    book_data = books_db[book_id]
    
    response = BookDetailResponse(
        id=book_id,
        title=book_data["title"],
        author=book_data["author"],
        genre=book_data["genre"],
        publication_year=book_data["publication_year"],
        pages=book_data["pages"],
        isbn=book_data["isbn"],
        available=book_data.get("available", True)
    )
    
    if book_id in borrow_records:
        record = borrow_records[book_id]
        response.borrowed_by = record["borrower_name"]
        response.borrowed_date = record["borrowed_date"]
        response.return_date = record["return_date"]
    
    return response

# ---------- POST /books ----------
@router.post("/books", response_model=BookResponse, status_code=status.HTTP_201_CREATED)
async def create_book(book: BookCreate):
    # Проверяем уникальность ISBN
    for existing_book in books_db.values():
        if existing_book["isbn"] == book.isbn:
            raise HTTPException(
                status_code=400,
                detail="Книга с таким ISBN уже существует"
            )
    
    book_id = get_next_id()
    # Сохраняем книгу в БД
    books_db[book_id] = {
        "title": book.title,
        "author": book.author,
        "genre": book.genre,
        "publication_year": book.publication_year,
        "pages": book.pages,
        "isbn": book.isbn,
        "available": True
    }
    
    return book_to_response(book_id, books_db[book_id])

# ---------- PUT /books/{book_id} ----------
@router.put("/books/{book_id}", response_model=BookResponse)
async def update_book(book_id: int, book_update: BookUpdate):
    # Проверяем существование книги
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Книга не найдена")
    
    current = books_db[book_id]
    
    # Получаем только те поля, которые были переданы в запросе
    update_data = book_update.dict(exclude_unset=True)
    
    # Если передан ISBN, проверяем его уникальность (исключая текущую книгу)
    if "isbn" in update_data:
        for other_id, other_book in books_db.items():
            if other_id != book_id and other_book["isbn"] == update_data["isbn"]:
                raise HTTPException(
                    status_code=400,
                    detail="Книга с таким ISBN уже существует"
                )
    
    # Обновляем поля
    current.update(update_data)
    
    # Сохраняем обновлённую книгу
    
    return book_to_response(book_id, books_db[book_id])

# ---------- DELETE /books/{book_id} ----------
@router.delete("/books/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_book(book_id: int):
    # Проверяем существование книги
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Книга не найдена")
    
    # Проверяем, что книга не взята
    if not books_db[book_id].get("available", True):
        raise HTTPException(
            status_code=400,
            detail="Нельзя удалить книгу, которая в данный момент взята"
        )
    
    # Удаляем книгу из БД
    del books_db[book_id]
    
    # Если есть запись о заимствовании, удаляем её 
    if book_id in borrow_records:
        del borrow_records[book_id]
    
    return None

# ---------- POST /books/{book_id}/borrow ----------
@router.post("/books/{book_id}/borrow", response_model=BookDetailResponse)
async def borrow_book(book_id: int, borrow_request: BorrowRequest):
    # Проверяем существование книги
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Книга не найдена")
    
    book_data = books_db[book_id]
    
    # Проверяем, доступна ли книга
    if not book_data.get("available", True):
        raise HTTPException(
            status_code=400,
            detail="Книга уже взята"
        )
    
    # Обновляем статус книги
    book_data["available"] = False
    
    # Вычисляем даты
    today = date.today()
    return_date = today + timedelta(days=borrow_request.return_days)
    
    # Сохраняем запись о заимствовании
    borrow_records[book_id] = {
        "borrower_name": borrow_request.borrower_name,
        "borrowed_date": today,
        "return_date": return_date
    }
    
    # Формируем ответ с деталями
    response = BookDetailResponse(
        id=book_id,
        title=book_data["title"],
        author=book_data["author"],
        genre=book_data["genre"],
        publication_year=book_data["publication_year"],
        pages=book_data["pages"],
        isbn=book_data["isbn"],
        available=False,
        borrowed_by=borrow_request.borrower_name,
        borrowed_date=today,
        return_date=return_date
    )
    return response

# ---------- POST /books/{book_id}/return ----------
@router.post("/books/{book_id}/return", response_model=BookResponse)
async def return_book(book_id: int):
    # Проверяем существование книги
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Книга не найдена")
    
    book_data = books_db[book_id]
    
    # Проверяем, что книга действительно взята
    if book_data.get("available", True):
        raise HTTPException(
            status_code=400,
            detail="Книга не была взята"
        )
    
    # Возвращаем книгу
    book_data["available"] = True
    
    # Удаляем запись о заимствовании
    if book_id in borrow_records:
        del borrow_records[book_id]
    
    return book_to_response(book_id, book_data)

# ---------- GET /stats ----------
@router.get("/stats")
async def get_library_stats():
    stats = {
        "total_books": 0,
        "available_books": 0,
        "borrowed_books": 0,
        "books_by_genre": {},
        "most_prolific_author": None
    }
    
    author_counts = {}
    
    for book_data in books_db.values():
        stats["total_books"] += 1
        
        # Доступностьф
        if book_data.get("available", True):
            stats["available_books"] += 1
        else:
            stats["borrowed_books"] += 1
        
        # Жанры
        genre = book_data["genre"]
        stats["books_by_genre"][genre] = stats["books_by_genre"].get(genre, 0) + 1
        
        # Авторы
        author = book_data["author"]
        author_counts[author] = author_counts.get(author, 0) + 1
    
    if author_counts:
        stats["most_prolific_author"] = max(author_counts, key=author_counts.get)
    
    return stats
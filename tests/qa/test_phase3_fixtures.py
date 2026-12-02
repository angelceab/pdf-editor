"""T-206 parte A: las fixtures de fase 3 son lo que dicen ser."""
import pymupdf

from conftest import TOC, WORD_PARAS, WORD_TABLE, WORD_TITLE


def test_bookmarks(pdf_bookmarks):
    with pymupdf.open(pdf_bookmarks) as d:
        assert d.page_count == 6
        assert d.get_toc() == TOC
        links = d[0].get_links()
        assert len(links) == 1 and links[0]["page"] == 4


def test_merge_set(pdf_merge_set):
    pages, sizes, rot = [], [], []
    for p in pdf_merge_set:
        with pymupdf.open(p) as d:
            pages.append(d.page_count)
            sizes.append(tuple(round(x) for x in d[0].mediabox[2:]))
            rot.append(d[0].rotation)
    assert pages == [3, 2, 1]
    assert sizes == [(595, 842), (792, 612), (595, 842)]
    assert rot == [0, 0, 90]


def test_photos_are_heavy_images(pdf_photos):
    assert pdf_photos.stat().st_size > 1_000_000
    with pymupdf.open(pdf_photos) as d:
        assert d.page_count == 3
        for page in d:
            (xref, *_), = page.get_images()
            info = d.extract_image(xref)
            assert (info["width"], info["height"]) == (2480, 3508)


def test_word_layout(pdf_word_layout):
    with pymupdf.open(pdf_word_layout) as d:
        page = d[0]
        text = page.get_text()
        for t in [WORD_TITLE, *WORD_PARAS]:
            assert t in text.replace("\n", " ")
        tabs = page.find_tables().tables
        assert len(tabs) == 1 and tabs[0].extract() == WORD_TABLE
        assert len(page.get_images()) == 1

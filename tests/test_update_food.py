"""Tests for PUT /api/food/<id> (FF-0143): the write path behind the food-only editor.

Editing a saved food edits the food record and nothing else: no diary entry is
created, past entries keep their own snapshot, another user's food is
indistinguishable from a missing one, and a blank barcode never deletes a scanned
code (FF-0081).
"""

import pytest

from app import db
from app.models.food import Food
from app.models.user import User


@pytest.fixture
def authed(client, test_user):
    """Log in by email - conftest's authenticated_client posts a username."""
    response = client.post(
        '/api/auth/login',
        json={'email': test_user.email, 'password': 'testpass123'},
    )
    assert response.status_code == 200, response.get_json()
    return client


def make_food(client, **overrides):
    payload = {
        'name': 'Oatmeal',
        'calories': 300,
        'protein_g': 10,
        'carbs_g': 40,
        'fat_g': 8,
        'serving_amount': 1,
        'serving_unit': 'cup',
        'serving_size': '1 cup',
        'brand': 'OldBrand',
        'barcode_id': '0123456789012',
    }
    payload.update(overrides)
    response = client.post('/api/food', json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()


def test_updates_the_food_and_returns_it(authed):
    food = make_food(authed)
    response = authed.put(f"/api/food/{food['id']}", json={
        'name': 'Oatmeal, cooked',
        'calories': 120,
        'protein_g': 4,
        'carbs_g': 22,
        'fat_g': 1.5,
        'brand': None,
        'serving_amount': 80,
        'serving_unit': 'g',
    })
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body['name'] == 'Oatmeal, cooked'
    assert body['calories'] == 120
    assert body['protein_g'] == 4
    assert body['carbs_g'] == 22
    assert body['fat_g'] == 1.5
    assert body['brand'] is None
    assert body['serving_amount'] == 80
    assert body['serving_unit'] == 'g'
    assert body['serving_size'] == '80 g'
    # A barcode the food already had survives an edit that does not mention it.
    assert body['barcode_id'] == '0123456789012'


def test_blank_barcode_never_deletes_a_scanned_code(authed):
    food = make_food(authed)
    response = authed.put(f"/api/food/{food['id']}", json={'barcode_id': '   ', 'calories': 301})
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body['barcode_id'] == '0123456789012'
    assert body['calories'] == 301


def test_rejects_bad_values_without_writing(authed):
    food = make_food(authed)
    url = f"/api/food/{food['id']}"
    assert authed.put(url, json={'calories': 0}).status_code == 400
    assert authed.put(url, json={'calories': 'lots'}).status_code == 400
    assert authed.put(url, json={'protein_g': -1}).status_code == 400
    assert authed.put(url, json={'serving_amount': 1, 'serving_unit': 'furlongs'}).status_code == 400
    assert authed.put(url, json={'name': '   '}).status_code == 400
    # The failed writes above left the food exactly as it was.
    body = next(f for f in authed.get('/api/food').get_json() if f['id'] == food['id'])
    assert body['calories'] == 300
    assert body['serving_unit'] == 'cup'


def test_another_users_food_is_indistinguishable_from_missing(authed, app):
    with app.app_context():
        other = User(username='other', email='other@test.com', age=30, gender='male', height=175, weight=80)
        other.set_password('testpass123')
        db.session.add(other)
        db.session.commit()
        theirs = Food(user_id=other.id, name='Secret Oatmeal', calories=10)
        db.session.add(theirs)
        db.session.commit()
        food_id = theirs.id
    assert authed.put(f'/api/food/{food_id}', json={'calories': 99}).status_code == 404


def test_requires_login(client):
    assert client.put('/api/food/1', json={'calories': 10}).status_code == 401


def test_editing_a_food_creates_no_diary_entry(authed):
    food = make_food(authed)
    authed.put(f"/api/food/{food['id']}", json={'calories': 301})
    logs = authed.get('/api/food/log').get_json()
    assert (logs.get('logs') if isinstance(logs, dict) else logs) == []
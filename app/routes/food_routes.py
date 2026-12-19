import os
import shutil
import uuid

from flask import Blueprint, request, jsonify, current_app, send_from_directory
from flask_login import login_required, current_user
from app.models.food import Food
from app.models.food_log import FoodLog
from app.config import Config
from app.utils.uploads import (
    remove_if_unreferenced,
    stored_file_path,
    upload_dir,
    uploads_root,
)
from app.utils.serving import (
    MACROS,
    normalise_servings,
    per_serving_from_totals,
    totals_from_per_serving,
)
from app.utils.quantities import apply_reference, apply_consumed
from app import db
from datetime import datetime, date, timedelta


bp = Blueprint('food', __name__)

FOOD_LOG_PHOTO_FOLDER = 'food_log_photos'


def _food_log_photo_dir():
    """Absolute path to the directory holding food log photos."""
    return upload_dir(FOOD_LOG_PHOTO_FOLDER)


def _has_allowed_extension(filename):
    """Whether a filename carries an extension allowed for food log photos."""
    if '.' not in filename:
        return False
    extension = filename.rsplit('.', 1)[1].lower()
    return extension in Config.ALLOWED_EXTENSIONS.get('food_log_photos', set())


def _remove_photo_file(photo_url):
    """Delete a stored photo, ignoring anything outside the uploads directory."""
    if not photo_url:
        return
    root = uploads_root()
    target = os.path.abspath(os.path.join(root, photo_url))
    if not target.startswith(root + os.sep):
        return
    try:
        os.remove(target)
    except OSError:
        pass


PER_SERVING_FIELDS = {
    'calories': 'calories_per_serving',
    'protein_g': 'protein_per_serving',
    'carbs_g': 'carbs_per_serving',
    'fat_g': 'fat_per_serving',
}


def _requested_per_serving(data):
    """Per-serving values supplied by a client, or None if it sent none.

    A client that sends `calories_per_serving` is describing the food; one that sends only
    `calories` is describing the log's total, which is the older contract and still works.
    """
    supplied = {
        macro: data.get(field)
        for macro, field in PER_SERVING_FIELDS.items()
        if data.get(field) is not None
    }
    if not supplied:
        return None
    # Only the macros the client actually described. Filling the gaps with 0 silently wiped
    # carbs and fat when a request carried protein_per_serving alone (FF-0093) - the rest of
    # this API treats an absent field as "no change", so this does too.
    return {macro: float(value or 0) for macro, value in supplied.items()}


def _apply_nutrition(log, data):
    """Set per-serving and totals on a log, in whichever unit the client used.

    Priority (FF-0083):
      1. explicit per-serving values -> totals are derived from them
      2. explicit totals             -> per-serving is derived from them
      3. a new serving count alone   -> totals are rescaled from the stored per-serving

    Case 3 is the bug this fixes: changing Number of Servings used to move the count and
    leave the macros untouched, so the two disagreed.
    """
    data = apply_consumed(log, data)
    servings = normalise_servings(
        data.get('number_of_servings', log.number_of_servings), default=1.0
    )
    supplied_per_serving = _requested_per_serving(data)

    if supplied_per_serving is not None:
        # Start from the log's current per-serving values and overlay what was supplied, so
        # updating one macro cannot zero the others (FF-0093).
        current = log.per_serving()
        base = {
            macro: supplied_per_serving[macro] if macro in supplied_per_serving else current[macro]
            for macro in MACROS
        }
    elif data.get('calories') is not None or any(
        data.get(macro) is not None for macro in MACROS[1:]
    ):
        totals = {
            macro: data.get(macro, getattr(log, macro)) for macro in MACROS
        }
        base = per_serving_from_totals(totals, servings)
    else:
        base = log.per_serving()

    totals = totals_from_per_serving(base, servings)

    for macro, field in PER_SERVING_FIELDS.items():
        setattr(log, field, None if base.get(macro) is None else float(base[macro]))
    log.calories = int(round(totals['calories'] or 0))
    log.protein_g = totals['protein_g'] or 0.0
    log.carbs_g = totals['carbs_g'] or 0.0
    log.fat_g = totals['fat_g'] or 0.0
    log.number_of_servings = servings


def _link_photo(photo_url):
    """A carried photo is shared, not copied (FF-0102).

    FF-0087 copied the file so every log owned its own, which multiplied one image into
    five (measured on the live tree). A log now references the same file as the log it was
    carried from, and deletion is reference-aware, so sharing cannot blank a neighbour.

    Returns the stored path, or None when the reference is unusable — a bad photo must not
    cost the user their log entry.
    """
    if not photo_url:
        return None
    try:
        source = stored_file_path(photo_url)
    except ValueError:
        return None
    return photo_url if os.path.isfile(source) else None


def _clean_barcode(value):
    """Normalise a supplied barcode, treating blank as absent (FF-0081).

    An empty string is not a barcode. Three write paths used to store one - the log PUT
    checked `is not None`, which an empty string passes - so saving the edit form with a
    blank field destroyed a code that had come from the scanner, and the linked Food
    followed when the log was synced.
    """
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _sync_linked_food(log, structured=False):
    """Copy edited nutrition onto the linked Food record.

    Other logs referencing the same food are deliberately left alone: each log
    keeps its own nutrition snapshot, per the Edit Food Log design.
    """
    if not log.food_id:
        return

    food = Food.query.filter_by(id=log.food_id, user_id=current_user.id).first()
    if not food:
        return

    food.name = log.food_name
    # Structured foods store a REFERENCE serving, never the last amount eaten.
    nutrition = log.per_serving() if structured and log.serving_amount else {
        macro: getattr(log, macro) for macro in MACROS
    }
    for macro, value in nutrition.items():
        setattr(food, macro, int(round(value)) if macro == 'calories' else value)
    food.serving_size = log.serving_size
    food.serving_amount = log.serving_amount
    food.serving_unit = log.serving_unit
    if log.brand is not None:
        food.brand = log.brand
    if _clean_barcode(log.barcode_id) is not None:
        food.barcode_id = _clean_barcode(log.barcode_id)


@bp.route('', methods=['GET'])
@login_required
def get_foods():
    """Search and get foods (user's foods + shared foods)."""
    search_query = request.args.get('q', '').strip()
    
    query = Food.query.filter(db.or_(Food.user_id == current_user.id, Food.user_id.is_(None)))
    if search_query:
        query = query.filter(Food.name.ilike(f'%{search_query}%'))
    foods = query.order_by(Food.name, Food.id).limit(100 if search_query else 1000).all()
    
    return jsonify([{
        'id': f.id,
        'user_id': f.user_id,
        'name': f.name,
        'calories': f.calories,
        'protein_g': f.protein_g,
        'carbs_g': f.carbs_g,
        'fat_g': f.fat_g,
        'serving_size': f.serving_size,
        'serving_amount': f.serving_amount,
        'serving_unit': f.serving_unit,
        'brand': f.brand,
        'barcode_id': f.barcode_id,
        # The search UI deduplicates imported foods against these (FF-0099).
        'external_id': f.external_id,
        'photo_url': f.photo_url,
        'created_at': f.created_at.isoformat() if f.created_at else None,
    } for f in foods]), 200


@bp.route('/search/openfoodfacts', methods=['GET'])
@login_required
def search_openfoodfacts():
    from app.utils.food_search import search, SearchLimited, SearchUnavailable
    import sqlite3
    query = request.args.get('q', '').strip()
    page = request.args.get('page', 1, type=int)
    if not 2 <= len(query) <= 100 or page is None or not 1 <= page <= 10:
        return jsonify({'error': 'Search must be 2–100 characters; page must be 1–10'}), 400
    try:
        return jsonify(search(query, page))
    except SearchLimited as exc:
        return jsonify({'error': str(exc)}), 429, {'Retry-After': '7'}
    except (SearchUnavailable, sqlite3.Error) as exc:
        current_app.logger.warning('Food search unavailable: %s', exc)
        return jsonify({'error': 'Open Food Facts is unavailable right now. Your saved foods still work.'}), 503


@bp.route('/recent', methods=['GET'])
@login_required
def get_recent_foods():
    """Get user's recently logged foods, using Food as source of truth."""
    days = request.args.get('days', 7, type=int)
    cutoff_date = datetime.now().date() - timedelta(days=days)

    logs = FoodLog.query.filter(
        FoodLog.user_id == current_user.id,
        FoodLog.date >= cutoff_date,
        FoodLog.food_id.isnot(None)
    ).order_by(FoodLog.id.desc()).all()

    # Group by food_id: count logs, track most recent date
    # Since logs are ordered by id desc, the first log per food_id is the most recent
    grouped = {}
    for log in logs:
        key = log.food_id
        if key not in grouped:
            grouped[key] = {
                'total_logs': 0,
                'last_logged': log.date,
                'serving_size': log.serving_size,
                'snapshot': log.to_dict(),
                # logs are ordered newest first, so the first photo encountered
                # is the most recent one for this food
                'photo_url': log.photo_url or None,
            }
        elif grouped[key]['photo_url'] is None and log.photo_url:
            grouped[key]['photo_url'] = log.photo_url
        grouped[key]['total_logs'] += 1

    # Get Food records for all food_ids
    food_ids = [fid for fid in grouped.keys()]
    foods = Food.query.filter(Food.id.in_(food_ids)).all()
    food_lookup = {f.id: f for f in foods}

    result = []
    for food_id, data in grouped.items():
        food = food_lookup.get(food_id)
        if food:
            result.append({
                **{key: data['snapshot'].get(key) for key in (
                    'serving_amount', 'serving_unit', 'amount', 'unit', 'number_of_servings',
                    'calories_per_serving', 'protein_per_serving', 'carbs_per_serving', 'fat_per_serving')},
                'food_name': food.name,
                'food_id': food_id,
                'calories': food.calories,
                'protein_g': food.protein_g,
                'carbs_g': food.carbs_g,
                'fat_g': food.fat_g,
                'serving_size': data['serving_size'],
                # The food's picture wins over whichever log happened to have one (FF-0102).
                'photo_url': food.photo_url or data['photo_url'],
                'brand': food.brand,
                'barcode_id': food.barcode_id,
                'total_logs': data['total_logs'],
                'last_logged': data['last_logged'].isoformat(),
            })

    # Sort by last_logged descending
    result.sort(key=lambda x: x['last_logged'], reverse=True)

    return jsonify(result), 200


@bp.route('', methods=['POST'])
@login_required
def create_food():
    """Create a custom food entry."""
    data = request.get_json()
    
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    name = data.get('name')
    calories = data.get('calories')
    protein_g = data.get('protein_g', 0.0)
    carbs_g = data.get('carbs_g', 0.0)
    fat_g = data.get('fat_g', 0.0)
    brand = data.get('brand')
    barcode_id = data.get('barcode_id')
    serving_size = data.get('serving_size')
    
    if not name or calories is None:
        return jsonify({'error': 'name and calories are required'}), 400
    
    try:
        calories = int(calories)
        protein_g = float(protein_g)
        carbs_g = float(carbs_g)
        fat_g = float(fat_g)
        
        if calories <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({'error': 'calories must be a positive integer'}), 400
    
    food_id = data.get('food_id')
    
    if food_id:
        food = Food.query.filter_by(
            id=int(food_id),
            user_id=current_user.id
        ).first()
        if food:
            food.name = name
            food.calories = calories
            food.protein_g = protein_g
            food.carbs_g = carbs_g
            food.fat_g = fat_g
            food.serving_size = serving_size
            food.brand = brand
            cleaned = _clean_barcode(barcode_id)
            if cleaned is not None:
                food.barcode_id = cleaned
    else:
        food = Food(
            user_id=current_user.id,
            name=name,
            calories=calories,
            protein_g=protein_g,
            carbs_g=carbs_g,
            fat_g=fat_g,
            serving_size=serving_size,
            brand=brand,
            barcode_id=_clean_barcode(barcode_id)
        )
        db.session.add(food)
    
    try:
        apply_reference(food, data)
    except (TypeError, ValueError) as exc:
        db.session.rollback()
        return jsonify({'error': str(exc)}), 400
    db.session.commit()
    
    return jsonify({
        'id': food.id,
        'user_id': food.user_id,
        'name': food.name,
        'calories': food.calories,
        'protein_g': food.protein_g,
        'carbs_g': food.carbs_g,
        'fat_g': food.fat_g,
        'serving_size': food.serving_size,
        'serving_amount': food.serving_amount,
        'serving_unit': food.serving_unit,
        'brand': food.brand,
        'barcode_id': food.barcode_id
    }), 201


@bp.route('/<int:food_id>', methods=['PUT'])
@login_required
def update_food(food_id):
    """Edit one of the user's own foods, without logging anything (FF-0143).

    Changing a food's details used to be a side effect of logging it: the old full
    editor submitted createFood with the food id and this record was rewritten on
    the way past. The re-add screen now opens a food-only editor instead, so fixing
    macros is a deliberate act that leaves past diary entries' snapshots alone.

    Fields are optional; only the ones supplied are written. A blank barcode means
    "leave the existing code alone", never "delete it" (FF-0081).
    """
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400

    food = Food.query.filter_by(id=food_id, user_id=current_user.id).first()
    if not food:
        return jsonify({'error': 'Food not found'}), 404

    if 'name' in data:
        name = data.get('name')
        if not isinstance(name, str) or not name.strip():
            return jsonify({'error': 'name is required'}), 400
        food.name = name.strip()

    if data.get('calories') is not None:
        try:
            calories = int(data['calories'])
            if calories <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({'error': 'calories must be a positive integer'}), 400
        food.calories = calories

    for field in ('protein_g', 'carbs_g', 'fat_g'):
        if data.get(field) is None:
            continue
        try:
            value = float(data[field])
        except (TypeError, ValueError):
            return jsonify({'error': f'{field} must be a number'}), 400
        if value < 0:
            return jsonify({'error': f'{field} must not be negative'}), 400
        setattr(food, field, value)

    if 'brand' in data:
        brand = data['brand']
        food.brand = brand.strip() if isinstance(brand, str) and brand.strip() else None
    if 'barcode_id' in data:
        cleaned = _clean_barcode(data['barcode_id'])
        if cleaned is not None:
            food.barcode_id = cleaned

    if any(key in data for key in ('serving_size', 'serving_amount', 'serving_unit')):
        try:
            apply_reference(food, data)
        except (TypeError, ValueError) as exc:
            db.session.rollback()
            return jsonify({'error': str(exc)}), 400

    db.session.commit()
    return jsonify(food.to_dict()), 200


@bp.route('/<int:food_id>', methods=['DELETE'])
@login_required
def delete_food(food_id):
    """Delete one of the user's own custom foods (FF-0065).

    The UI has always called this; the handler did not exist, so the trash can did
    nothing. Shared foods (user_id NULL) are not the user's to delete, and a food
    belonging to someone else must not be distinguishable from one that does not
    exist — both answer 404.

    Diary entries that reference this food are snapshots of what was eaten, so they
    are detached rather than deleted: tidying up a custom food must never make a
    logged meal disappear from the diary.
    """
    food = Food.query.filter_by(id=food_id, user_id=current_user.id).first()
    if not food:
        return jsonify({'error': 'Food not found'}), 404

    logs_kept = FoodLog.query.filter_by(user_id=current_user.id, food_id=food.id).update(
        {'food_id': None}, synchronize_session=False
    )
    db.session.delete(food)
    db.session.commit()

    # Report how many diary entries were detached, so the UI can say what happened
    # instead of leaving the user to notice that their diary is unchanged.
    return jsonify({
        'message': 'Food deleted',
        'id': food_id,
        'logs_kept': logs_kept or 0,
    }), 200


@bp.route('/log', methods=['GET'])
@login_required
def get_food_logs():
    """Get food logs for user on specified date."""
    date_param = request.args.get('date')
    
    if date_param:
        try:
            log_date = datetime.strptime(date_param, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': 'Invalid date format. Use YYYY-MM-DD'}), 400
    else:
        log_date = date.today()
    
    logs = FoodLog.query.filter_by(
        user_id=current_user.id,
        date=log_date
    ).order_by(FoodLog.meal_type).all()
    
    total_calories = sum(log.calories for log in logs)
    total_protein = sum(log.protein_g for log in logs)
    total_carbs = sum(log.carbs_g for log in logs)
    total_fat = sum(log.fat_g for log in logs)
    
    return jsonify({
        'date': log_date.isoformat(),
        'logs': [{
            'id': log.id,
            **log.to_dict(),
            'food_name': log.food_name,
            'calories': log.calories,
            'protein_g': log.protein_g,
            'carbs_g': log.carbs_g,
            'fat_g': log.fat_g,
            'meal_type': log.meal_type,
            'brand': log.brand,
            'food_id': log.food_id,
            'serving_size': log.serving_size,
            'number_of_servings': log.number_of_servings,
            'photo_url': log.photo_url,
        } for log in logs],
        'totals': {
            'total_calories': total_calories,
            'total_protein': total_protein,
            'total_carbs': total_carbs,
            'total_fat': total_fat
        }
    }), 200


@bp.route('/log', methods=['POST'])
@login_required
def create_food_log():
    """Add food entry to daily log."""
    data = request.get_json()
    
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    food_name = data.get('food_name')
    calories = data.get('calories')
    protein_g = data.get('protein_g', 0.0)
    carbs_g = data.get('carbs_g', 0.0)
    fat_g = data.get('fat_g', 0.0)
    brand = data.get('brand')
    barcode_id = data.get('barcode_id')
    serving_size = data.get('serving_size')
    number_of_servings = data.get('number_of_servings')
    photo_url = data.get('photo_url')
    date_param = data.get('date')
    meal_type = data.get('meal_type')
    
    if not food_name or calories is None or not date_param or not meal_type:
        return jsonify({'error': 'food_name, calories, date, and meal_type are required'}), 400
    
    valid_meal_types = ['breakfast', 'lunch', 'dinner', 'snack']
    if meal_type not in valid_meal_types:
        return jsonify({'error': f'meal_type must be one of: {", ".join(valid_meal_types)}'}), 400
    
    try:
        calories = int(calories)
        protein_g = float(protein_g)
        carbs_g = float(carbs_g)
        fat_g = float(fat_g)
        log_date = datetime.strptime(date_param, '%Y-%m-%d').date()
        
        if calories <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({'error': 'calories must be a positive integer and date must be YYYY-MM-DD'}), 400
    
    if number_of_servings is not None:
        try:
            number_of_servings = float(number_of_servings)
            if number_of_servings <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({'error': 'number_of_servings must be a positive number'}), 400
    number_of_servings = normalise_servings(number_of_servings, default=1.0)
    
    if data.get('external_food_token'):
        from app.utils.food_search import import_reference
        try:
            imported, snapshot = import_reference(data['external_food_token'], current_user.id)
            data = {**data, 'food_id': imported.id}
            # A food the owner already saved keeps its own portion basis: the provider
            # snapshot only fills gaps, so a stale search hit cannot mix a per-100g
            # record with a package-serving one (FF-0134). Foods saved before the
            # reference was structured fall back to the snapshot unchanged.
            saved = {}
            if imported.serving_amount and imported.serving_unit:
                saved = {
                    'serving_amount': imported.serving_amount,
                    'serving_unit': imported.serving_unit,
                    'serving_size': imported.serving_size,
                    'calories': imported.calories,
                    'protein_g': imported.protein_g,
                    'carbs_g': imported.carbs_g,
                    'fat_g': imported.fat_g,
                }
            fallbacks = {**snapshot, **saved}
            for key in ('serving_amount', 'serving_unit', 'serving_size'):
                if key in fallbacks:
                    data.setdefault(key, fallbacks[key])
            for macro, field in PER_SERVING_FIELDS.items():
                if macro in fallbacks:
                    data.setdefault(field, fallbacks[macro])
        except (TypeError, ValueError) as exc:
            db.session.rollback()
            return jsonify({'error': str(exc)}), 400

    # Get brand/barcode_id from food reference or request data
    brand = None
    barcode_id = None
    food = None
    structured = any(key in data for key in ('amount', 'unit', 'serving_amount', 'serving_unit'))
    if data.get('food_id'):
        food = Food.query.filter_by(
            id=int(data['food_id']),
            user_id=current_user.id
        ).first()
        if not food:
            return jsonify({'error': 'Food not found'}), 404
        if food and not structured:
            food.name = data.get('food_name', food.name)
            food.calories = data.get('calories', food.calories)
            food.protein_g = data.get('protein_g', food.protein_g)
            food.carbs_g = data.get('carbs_g', food.carbs_g)
            food.fat_g = data.get('fat_g', food.fat_g)
            food.brand = data.get('brand', food.brand)
            incoming = _clean_barcode(data.get('barcode_id'))
            if incoming is not None:
                food.barcode_id = incoming
            if serving_size is not None:
                food.serving_size = serving_size
            db.session.commit()
            brand = food.brand
            barcode_id = food.barcode_id
    else:
        brand = data.get('brand')
        barcode_id = _clean_barcode(data.get('barcode_id'))
    
    # A carried photo is linked, not duplicated (FF-0102).
    photo_url = _link_photo(photo_url) if photo_url else None

    food_log = FoodLog(
        user_id=current_user.id,
        food_id=data.get('food_id'),
        food_name=food_name,
        calories=calories,
        protein_g=protein_g,
        carbs_g=carbs_g,
        fat_g=fat_g,
        serving_size=serving_size,
        number_of_servings=number_of_servings,
        photo_url=photo_url,
        brand=brand,
        barcode_id=barcode_id,
        date=log_date,
        meal_type=meal_type
    )
    
    # One arithmetic path for every write: totals and per-serving stay consistent no
    # matter which unit the client sent (FF-0083).
    try:
        if food and food.serving_amount:
            food_log.serving_amount = food.serving_amount
            food_log.serving_unit = food.serving_unit
            food_log.serving_size = food.serving_size
            if structured:
                data = dict(data)
                for macro, field in PER_SERVING_FIELDS.items():
                    setattr(food_log, field, getattr(food, macro))
                    data.setdefault(field, getattr(food, macro))
                brand, barcode_id = food.brand, food.barcode_id
                food_log.brand, food_log.barcode_id = brand, barcode_id
        _apply_nutrition(food_log, {**data, 'number_of_servings': number_of_servings})
    except (TypeError, ValueError) as exc:
        db.session.rollback()
        return jsonify({'error': str(exc)}), 400

    db.session.add(food_log)
    db.session.commit()
    
    return jsonify({
        **food_log.to_dict(),
        'id': food_log.id,
        'food_name': food_log.food_name,
        'calories': food_log.calories,
        'protein_g': food_log.protein_g,
        'carbs_g': food_log.carbs_g,
        'fat_g': food_log.fat_g,
        'serving_size': food_log.serving_size,
        'number_of_servings': food_log.number_of_servings,
        'photo_url': food_log.photo_url,
        'brand': food_log.brand,
        'barcode_id': food_log.barcode_id,
        'date': food_log.date.isoformat(),
        'meal_type': food_log.meal_type
    }), 201


@bp.route('/latest-photo', methods=['GET'])
@login_required
def latest_photo():
    """The picture for a food: its own first, then the newest one logged (FF-0102).

    This used to search the user's logs by name to *infer* which picture belonged to a
    food, which is why carrying a photo needed a lookup and a copy. The food now stores
    its picture, so this is normally a column read; the log search remains as a fallback
    for rows written before that column existed.
    """
    food_id = request.args.get('food_id')
    food_name = request.args.get('food_name')

    food = None
    if food_id:
        food = Food.query.filter_by(id=food_id, user_id=current_user.id).first()
    elif food_name:
        food = Food.query.filter_by(name=food_name, user_id=current_user.id).first()

    if food and food.photo_url:
        return jsonify({'photo_url': food.photo_url, 'food_id': food.id, 'source': 'food'}), 200

    query = FoodLog.query.filter(
        FoodLog.user_id == current_user.id,
        FoodLog.photo_url.isnot(None),
    )
    if food_id:
        query = query.filter(FoodLog.food_id == food_id)
    elif food_name:
        query = query.filter(FoodLog.food_name == food_name)
    else:
        return jsonify({'photo_url': None, 'log_id': None}), 200

    log = query.order_by(FoodLog.date.desc(), FoodLog.id.desc()).first()
    if not log:
        return jsonify({'photo_url': None, 'log_id': None}), 200
    return jsonify({'photo_url': log.photo_url, 'log_id': log.id, 'source': 'log'}), 200


@bp.route('/log/copy', methods=['POST'])
@login_required
def copy_meal():
    """Copy every entry of one meal onto another date and meal (FF-0082).

    Copies each log's own snapshot rather than re-reading the linked Food: a log keeps the
    nutrition it was logged with, and a copy must reproduce what was eaten, not what the
    food happens to say today. The photo is deliberately not copied - it belongs to that
    meal on that day, and two rows pointing at one file have no clear owner.
    """
    data = request.get_json() or {}

    try:
        from_date = datetime.strptime(data['from_date'], '%Y-%m-%d').date()
        to_date = datetime.strptime(data['to_date'], '%Y-%m-%d').date()
    except (KeyError, TypeError, ValueError):
        return jsonify({'error': 'from_date and to_date are required, as YYYY-MM-DD'}), 400

    from_meal = data.get('from_meal_type')
    to_meal = data.get('to_meal_type') or from_meal
    valid_meal_types = ['breakfast', 'lunch', 'dinner', 'snack']
    if from_meal not in valid_meal_types or to_meal not in valid_meal_types:
        return jsonify(
            {'error': f'meal types must be one of: {", ".join(valid_meal_types)}'}
        ), 400

    source = (
        FoodLog.query
        .filter_by(user_id=current_user.id, date=from_date, meal_type=from_meal)
        .order_by(FoodLog.id)
        .all()
    )
    if not source:
        return jsonify({'error': 'That meal is empty, so there is nothing to copy'}), 400

    created = []
    for log in source:
        copy = FoodLog(
            user_id=current_user.id,
            food_id=log.food_id,
            food_name=log.food_name,
            calories=log.calories,
            protein_g=log.protein_g,
            carbs_g=log.carbs_g,
            fat_g=log.fat_g,
            calories_per_serving=log.calories_per_serving,
            protein_per_serving=log.protein_per_serving,
            carbs_per_serving=log.carbs_per_serving,
            fat_per_serving=log.fat_per_serving,
            serving_size=log.serving_size,
            serving_amount=log.serving_amount,
            serving_unit=log.serving_unit,
            amount=log.amount,
            unit=log.unit,
            number_of_servings=log.number_of_servings,
            brand=log.brand,
            barcode_id=log.barcode_id,
            date=to_date,
            meal_type=to_meal,
            # The copy shows the same picture: one file, two rows (FF-0102).
            photo_url=log.photo_url,
        )
        db.session.add(copy)
        created.append(copy)

    db.session.commit()
    current_app.logger.info(
        f"Copy meal: {len(created)} entries {from_date}/{from_meal} -> {to_date}/{to_meal}"
    )

    return jsonify({
        'copied': len(created),
        'to_date': to_date.isoformat(),
        'to_meal_type': to_meal,
        'logs': [log.to_dict() for log in created],
    }), 201


@bp.route('/log/<int:log_id>', methods=['GET'])
@login_required
def get_food_log(log_id):
    """Get a single food log entry.

    Scoped to the current user, and another user's log returns 404 rather than
    403 so the endpoint does not reveal whether the id exists.
    """
    log = FoodLog.query.filter_by(
        id=log_id,
        user_id=current_user.id
    ).first()

    if not log:
        return jsonify({'error': 'Food log not found'}), 404

    return jsonify(log.to_dict()), 200


@bp.route('/log/<int:log_id>', methods=['DELETE'])
@login_required
def delete_food_log(log_id):
    """Delete a food log entry and orphaned food items."""
    log = FoodLog.query.filter_by(
        id=log_id,
        user_id=current_user.id
    ).first()
    
    if not log:
        return jsonify({'error': 'Food log not found'}), 404
    
    food_name = log.food_name
    db.session.delete(log)
    db.session.commit()
    
    remaining = FoodLog.query.filter_by(
        user_id=current_user.id,
        food_name=food_name
    ).first()
    
    if not remaining:
        food = Food.query.filter_by(
            user_id=current_user.id,
            name=food_name
        ).first()
        if food:
            db.session.delete(food)
            db.session.commit()
    
    return jsonify({'message': 'Food log deleted'}), 200


@bp.route('/log/<int:log_id>', methods=['PUT'])
@login_required
def update_food_log(log_id):
    """Update a food log entry."""
    log = FoodLog.query.filter_by(
        id=log_id,
        user_id=current_user.id
    ).first()
    if not log:
        return jsonify({'error': 'Food log not found'}), 404

    data = request.get_json() or {}

    valid_meal_types = ['breakfast', 'lunch', 'dinner', 'snack']
    if data.get('meal_type') is not None and data['meal_type'] not in valid_meal_types:
        return jsonify(
            {'error': f'meal_type must be one of: {", ".join(valid_meal_types)}'}
        ), 400

    try:
        if data.get('number_of_servings') is not None:
            if float(data['number_of_servings']) <= 0:
                raise ValueError
        if data.get('calories') is not None and int(data['calories']) <= 0:
            raise ValueError

        nutrition_supplied = (
            data.get('calories') is not None
            or any(key in data for key in ('amount', 'unit', 'serving_amount', 'serving_unit'))
            or data.get('number_of_servings') is not None
            or _requested_per_serving(data) is not None
            or any(data.get(macro) is not None for macro in MACROS[1:])
        )
        if nutrition_supplied:
            _apply_nutrition(log, data)

        if data.get('date') is not None:
            log.date = datetime.strptime(data['date'], '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return jsonify({
            'error': 'calories must be a positive integer, number_of_servings a '
                     'positive number, and date must be YYYY-MM-DD'
        }), 400

    if data.get('food_name') is not None:
        log.food_name = data['food_name']
    if data.get('meal_type') is not None:
        log.meal_type = data['meal_type']
    if data.get('serving_size') is not None:
        log.serving_size = data['serving_size']
    if data.get('brand') is not None:
        log.brand = data['brand']
    if 'barcode_id' in data:
        cleaned = _clean_barcode(data.get('barcode_id'))
        if cleaned is not None:
            log.barcode_id = cleaned
    if data.get('photo_url') is not None:
        log.photo_url = data['photo_url']

    _sync_linked_food(log, structured=any(key in data for key in (
        'amount', 'unit', 'serving_amount', 'serving_unit')) or _requested_per_serving(data) is not None)

    db.session.commit()
    current_app.logger.info(
        f"Update food log: log_id={log_id} name={log.food_name} "
        f"cal={log.calories} date={log.date}"
    )

    return jsonify(log.to_dict()), 200


@bp.route('/log/<int:log_id>/photo', methods=['POST'])
@login_required
def upload_food_log_photo(log_id):
    """Attach or replace the photo on a food log entry."""
    log = FoodLog.query.filter_by(
        id=log_id,
        user_id=current_user.id
    ).first()
    if not log:
        return jsonify({'error': 'Food log not found'}), 404

    if 'photo' not in request.files:
        return jsonify({'error': 'No photo provided'}), 400

    file = request.files['photo']
    if not file.filename:
        return jsonify({'error': 'No photo selected'}), 400
    if not _has_allowed_extension(file.filename):
        return jsonify({'error': 'Invalid file type'}), 400

    extension = file.filename.rsplit('.', 1)[1].lower()
    filename = f"{uuid.uuid4().hex}.{extension}"
    photo_dir = _food_log_photo_dir()
    os.makedirs(photo_dir, exist_ok=True)
    file.save(os.path.join(photo_dir, filename))

    # Replace any previous photo so old files don't accumulate - but only if this log was
    # its last reference (FF-0102).
    previous = log.photo_url
    log.photo_url = f"{FOOD_LOG_PHOTO_FOLDER}/{filename}"
    db.session.commit()
    if previous and previous != log.photo_url:
        remove_if_unreferenced(previous)
    if log.food_id:
        food = Food.query.filter_by(id=log.food_id, user_id=current_user.id).first()
        if food and not food.photo_url:
            food.photo_url = log.photo_url
            db.session.commit()

    return jsonify({'id': log.id, 'photo_url': log.photo_url}), 200


@bp.route('/log/<int:log_id>/photo', methods=['DELETE'])
@login_required
def delete_food_log_photo(log_id):
    """Remove the photo from a food log entry."""
    log = FoodLog.query.filter_by(
        id=log_id,
        user_id=current_user.id
    ).first()
    if not log:
        return jsonify({'error': 'Food log not found'}), 404

    if not log.photo_url:
        return jsonify({'error': 'Food log has no photo'}), 404

    removed = log.photo_url
    log.photo_url = None
    db.session.commit()
    # The food and any sibling logs may still show this file (FF-0102).
    kept = not remove_if_unreferenced(removed)

    return jsonify({'message': 'Photo deleted', 'id': log.id, 'file_kept': kept}), 200


@bp.route('/uploads/<path:filename>')
@login_required
def serve_food_log_upload(filename):
    """Serve an uploaded food log photo.

    ``photo_url`` is stored relative to the uploads root (e.g.
    ``food_log_photos/<file>.jpg``), so resolve against that root.
    """
    from app.utils.uploads import is_private_derivative
    if is_private_derivative(filename):
        return jsonify({'error': 'Photo not found'}), 404
    if request.args.get('thumbnail') == '1':
        from app.utils.uploads import has_photo_access
        from app.utils.photo_thumbnails import image_file
        from flask import send_file
        if not has_photo_access(filename, current_user.id):
            return jsonify({'error': 'Photo not found'}), 404
        try:
            response = send_file(image_file(filename, thumbnail=True), conditional=True)
        except (FileNotFoundError, ValueError):
            return jsonify({'error': 'Photo not found'}), 404
        response.headers['Cache-Control'] = 'private, max-age=3600'
        return response
    return send_from_directory(uploads_root(), filename)


@bp.route('/daily', methods=['GET'])
@login_required
def get_daily_totals():
    """Get daily nutritional totals."""
    date_param = request.args.get('date')
    
    if date_param:
        try:
            target_date = datetime.strptime(date_param, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': 'Invalid date format. Use YYYY-MM-DD'}), 400
    else:
        target_date = date.today()
    
    logs = FoodLog.query.filter_by(
        user_id=current_user.id,
        date=target_date
    ).all()
    
    total_calories = sum(log.calories for log in logs)
    total_protein = sum(log.protein_g for log in logs)
    total_carbs = sum(log.carbs_g for log in logs)
    total_fat = sum(log.fat_g for log in logs)
    
    calorie_goal = current_user.daily_calorie_goal or 2000
    calories_remaining = calorie_goal - total_calories
    
    return jsonify({
        'total_calories': total_calories,
        'total_protein': round(total_protein, 1),
        'total_carbs': round(total_carbs, 1),
        'total_fat': round(total_fat, 1),
        'calorie_goal': calorie_goal,
        'calories_remaining': calories_remaining,
    }), 200


@bp.route('/macro-goals', methods=['GET'])
@login_required
def get_macro_goals():
    """Get macro goals computed from calorie goal."""
    calorie_goal = current_user.daily_calorie_goal or 2000
    protein = round(calorie_goal * 0.30 / 4)
    carbs = round(calorie_goal * 0.40 / 4)
    fat = round(calorie_goal * 0.30 / 9)
    return jsonify({
        'protein': protein,
        'carbs': carbs,
        'fat': fat,
    }), 200


@bp.route('/macro-goals', methods=['PUT'])
@login_required
def set_macro_goals():
    """Update calorie goal (macro goals are computed from it)."""
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    if 'calorie_goal' in data:
        current_user.daily_calorie_goal = int(data['calorie_goal'])
        db.session.commit()
    
    calorie_goal = current_user.daily_calorie_goal or 2000
    protein = round(calorie_goal * 0.30 / 4)
    carbs = round(calorie_goal * 0.40 / 4)
    fat = round(calorie_goal * 0.30 / 9)
    return jsonify({
        'protein': protein,
        'carbs': carbs,
        'fat': fat,
    }), 200

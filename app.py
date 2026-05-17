from curses import flash

from flask import Flask, render_template, request, redirect, url_for , flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
import datetime
from sqlalchemy import func
from fpdf import FPDF
from flask import make_response

import arabic_reshaper
from bidi.algorithm import get_display

import os


login_manager = LoginManager()
login_manager.login_view = 'login'# login page 


app = Flask(__name__)
login_manager.init_app(app)
   
      # --------- database configuration --------------

app.config['SECRET_KEY'] = 'mysecretkey123' # مفتاح أمان لتشفير الجلسات
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///site.db'
db = SQLAlchemy(app)



                  # --- الجداول (Models) ---

class User(db.Model,UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(20), unique=True, nullable=False)
    password = db.Column(db.String(60), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    orders = db.relationship('Order', backref='customer', lazy=True)

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('item.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), default='جديد')
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    product = db.relationship('item', backref='orders')

    datetime = db.Column(db.DateTime, default=datetime.datetime.utcnow)



class item(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    stock = db.Column(db.Integer, default=0)


# ------ correct
def format_ar(text):
    # دالة لتصحيح اتجاه وشكل الحروف العربية للـ PDF
    reshaped_text = arabic_reshaper.reshape(text)
    return get_display(reshaped_text)

      # ---------- maneger login ------------ 




@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

     # ----- routes ------

@app.route('/new_stock' , methods=['GET', 'POST'])
@login_required

def new_stock():
    if current_user.role != 'Store Manager' and current_user.role != 'admin':
        return "غير مسموح لك بالدخول هنا!", 403
    if request.method == 'POST':
        name = request.form.get('name')
        stock = int(request.form.get('stock'))
        existing_item = item.query.filter_by(name=name).first()
        if existing_item:
            existing_item.stock += stock
        else:
            new_item = item(name=name, stock=stock)
            db.session.add(new_item)
            db.session.commit()
            flash(f'تم إضافة المنتج "{name}" بنجاح! يمكنك إضافة منتج آخر.')
            return redirect(url_for('new_stock'))
          
    return render_template('add_stock.html', items=item)


@app.route('/last_orders')
@login_required 

def last_orders():
    orders = Order.query.order_by(Order.id.desc()).limit(5).all()
    return render_template('last_orders.html', orders=orders)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('home'))
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        print(User.password)
        user = User.query.filter_by(username=username).first()
        if user and user.password == password:
            login_user(user)
            return redirect(url_for('home'))
        else:
            return 'فشل تسجيل الدخول'
    return render_template('login.html')


@app.route('/')
@login_required  
def home():
    items = item.query.all()
    return render_template('index.html', items=items)




@app.route('/logout')
@login_required 
def logout():
    logout_user()
    return redirect(url_for('login'))
    
@app.route('/manager')
@login_required
def manager_dashboard():
    # التأكد أن المستخدم هو مدير مخزن فقط
    if current_user.role != 'Store Manager' and current_user.role != 'admin':
        return "غير مسموح لك بالدخول هنا!", 403
    
    # جلب جميع الطلبات من الأحدث إلى الأقدم
    all_orders = Order.query.order_by(Order.id.desc()).all()

    return render_template('manager.html', orders=all_orders)

@app.route('/update_order/<int:order_id>/<string:new_status>')
@login_required
def update_order(order_id, new_status):
    if current_user.role != 'Store Manager' and current_user.role != 'admin':
        return "خطأ في الصلاحيات", 403
        
    order = Order.query.get(order_id)
    if new_status == 'جاهز':
        if order.product.stock >= order.quantity:
            order.product.stock -= order.quantity
            
            if order.product.stock == 0:
                print("run out of stock")
                
        else:
            flash("المخزون غير كافٍ لتجهيز هذا الطلب!")
            return redirect(url_for('manager_dashboard'))

    # 4. تحديث حالة الطلب وحفظ كل شيء
    order.status = new_status
    db.session.commit()
    
    return redirect(url_for('manager_dashboard'))


@app.route('/statistics')
@login_required
def statistics():
    if current_user.role not in ['admin', 'Store Manager']:
        return "غير مسموح", 403

    # 1. إحصائيات الاستهلاك الإجمالي (الطلبات التي تمت الموافقة عليها)
    # نجمع كميات الطلبات في الشهر الحالي
    total_consumed = db.session.query(func.sum(Order.quantity)).filter(Order.status == 'جاهز').scalar() or 0
    
    # 2. إحصائيات الكميات المضافة (نفترض وجود جدول للتوريدات أو نعتمد المخزون الحالي كمرجع)
    # إذا كان لديك حقل تاريخ إضافة في جدول Item:
    total_added = db.session.query(func.sum(item.stock)).scalar() or 0 

    items = item.query.all()
    return render_template('statistics.html', 
                           items=items, 
                           total_consumed=total_consumed, 
                           total_added=total_added)



@app.route('/download/report')
@login_required
def download_report():
    if current_user.role not in ['admin', 'Store Manager']:
        return "صلاحيات غير كافية", 403

    try:
        # 1. إنشاء الكائن
        pdf = FPDF()
        pdf.add_page()
        
        # 2. تحميل الخط (تأكد من المسار)
        font_path = os.path.join(app.root_path, 'static', 'fonts', 'Cairo-Regular.ttf')
        if not os.path.exists(font_path):
            return f"خطأ: ملف الخط غير موجود في {font_path}", 500
        
        pdf.add_font('Cairo', '', font_path)
        pdf.set_font('Cairo', size=12)

        # 3. جلب البيانات (محاطة بـ try لضمان عدم توقف الكود)
        all_items = item.query.all()
        
        # 4. كتابة الديباجة
        pdf.cell(0, 10, format_ar("الجمهورية الجزائرية الديمقراطية الشعبية"), ln=True, align='C')
        pdf.cell(0, 10, format_ar("وزارة العدل"), ln=True, align='C')
        pdf.ln(10)
        
        # 5. الجدول
        pdf.cell(60, 10, format_ar("الكمية المتبقية"), border=1, align='C')
        pdf.cell(60, 10, format_ar("الكمية المستهلكة"), border=1, align='C')
        pdf.cell(70, 10, format_ar("اسم الصنف"), border=1, align='C')
        pdf.ln()

        for row in all_items:
            # كتابة البيانات الأساسية للتأكد من عمل الحلقة
            pdf.cell(60, 10, str(row.stock), border=1, align='C')
            pdf.cell(60, 10, "0", border=1, align='C') # رقم مؤقت للفحص
            pdf.cell(70, 10, format_ar(row.name), border=1, align='C')
            pdf.ln()

        # 6. التوقيع
        pdf.ln(20)
        pdf.cell(0, 10, format_ar("المسؤول عن المخزن"), ln=True, align='L')

        # 7. التصدير (هنا قد تحدث المشكلة)
        pdf_output = pdf.output() # في fpdf2 نستخدم output() مباشرة بدون dest='S'
        
        response = make_response(pdf_output)
        response.headers.set('Content-Disposition', 'attachment', filename='report.pdf')
        response.headers.set('Content-Type', 'application/pdf')
        return response

    except Exception as e:
        # سيظهر الخطأ في المتصفح بدلاً من عدم تحميل شيء
        return f"خطأ تقني: {str(e)}", 500


@app.route('/create_order', methods=['POST'])
@login_required
def create_order(): 
    full_item_name = request.form.get('item_name')
    quantity_str = request.form.get('quantity')

    # التأكد من إدخال بيانات
    if not full_item_name or not quantity_str:
        flash("يرجى اختيار المنتج وتحديد الكمية!", "danger")
        return redirect(url_for('home'))

    # تنظيف الاسم (أخذ ما قبل القوس)
    clean_name = full_item_name.split(' (')[0].strip()
    quantity = int(quantity_str)

    # البحث عن المنتج
    target_item = item.query.filter_by(name=clean_name).first()

    # 1. التحقق من وجود المنتج
    if not target_item:
        flash(f"خطأ: المنتج '{clean_name}' غير موجود في النظام!", "danger")
        return redirect(url_for('home'))

    # 2. التحقق من توفر الكمية
    if quantity > target_item.stock:
        flash(f"عذراً، الكمية المتاحة من {target_item.name} هي {target_item.stock} فقط!", "warning")
        return redirect(url_for('home'))

    # 3. إتمام الطلب بنجاح
    new_order = Order(
        item_id=target_item.id,
        quantity=quantity,
        user_id=current_user.id
    )
    
    db.session.add(new_order)
    db.session.commit()
    
    flash(f"تم إرسال طلبك لـ ({quantity} {target_item.name}) بنجاح!", "success")
    return redirect(url_for('home'))



#  ----- main ---- 

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        if not item.query.first():
            item1 = item(name='منتج 1', stock=10)
            item2 = item(name='منتج 2', stock=20)
            item3 = item(name='منتج 3', stock=30)
            db.session.add_all([item1, item2, item3])
            db.session.commit()
            print("database created of broducts ")

        
        if not User.query.first():
            admin_user = User(username='admin', password='123', role = "Store Manager")
            employee_user = User(username='employee', password='123', role='employee')
            db.session.add_all([admin_user, employee_user])
            db.session.commit()
            print("new user created")

    app.run(debug=True)     


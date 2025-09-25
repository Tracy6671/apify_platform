from flask import render_template # 导入render_template函数
from . import home_bp # 导入home蓝图

@home_bp.route('/')
def home():
    # 主页面
    return render_template('home.html') # 加载home.html模板


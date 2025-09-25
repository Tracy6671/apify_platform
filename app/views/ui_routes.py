from flask import render_template
from . import ui_bp

@ui_bp.route('/ui_test')
def ui_test():
    # UI测试界面
    return render_template('ui_test.html') # 加载ui测试界面模板
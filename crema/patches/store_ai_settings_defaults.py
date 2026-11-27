from crema.install import after_install


def execute():
	"""sites that installed crema before after_install existed: store Crema AI Settings' defaults"""
	after_install()

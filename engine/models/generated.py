# This is an auto-generated Django model module.
# You'll have to do the following manually to clean this up:
#   * Rearrange models' order
#   * Make sure each model has one field with primary_key=True
#   * Make sure each ForeignKey and OneToOneField has `on_delete` set to the desired behavior
#   * Remove `managed = False` lines if you wish to allow Django to create, modify, and delete the table
# Feel free to rename the models, but don't rename db_table values or field names.
from django.db import models


class Checkpoint(models.Model):
    checkpointid = models.BigAutoField(primary_key=True)
    routeid = models.ForeignKey('Route', models.DO_NOTHING, db_column='routeid')
    sequencenumber = models.IntegerField()
    distancefromstart = models.DecimalField(max_digits=12, decimal_places=2)
    latitude = models.DecimalField(max_digits=10, decimal_places=7)
    longitude = models.DecimalField(max_digits=10, decimal_places=7)
    estimatedarrival = models.DateTimeField(blank=True, null=True)
    createdat = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'checkpoint'
        unique_together = (('routeid', 'sequencenumber'),)


class Checkpointrisk(models.Model):
    checkpointriskid = models.BigAutoField(primary_key=True)
    checkpointid = models.OneToOneField(Checkpoint, models.DO_NOTHING, db_column='checkpointid')
    weatherforecastid = models.ForeignKey('Weatherforecast', models.DO_NOTHING, db_column='weatherforecastid')
    windrisklevelid = models.ForeignKey('Risklevel', models.DO_NOTHING, db_column='windrisklevelid', blank=True, null=True)
    rainrisklevelid = models.ForeignKey('Risklevel', models.DO_NOTHING, db_column='rainrisklevelid', related_name='checkpointrisk_rainrisklevelid_set', blank=True, null=True)
    snowrisklevelid = models.ForeignKey('Risklevel', models.DO_NOTHING, db_column='snowrisklevelid', related_name='checkpointrisk_snowrisklevelid_set', blank=True, null=True)
    finalrisklevelid = models.ForeignKey('Risklevel', models.DO_NOTHING, db_column='finalrisklevelid', related_name='checkpointrisk_finalrisklevelid_set')
    evaluatedat = models.DateTimeField()
    loadrisklevelid = models.ForeignKey('Risklevel', models.DO_NOTHING, db_column='loadrisklevelid', related_name='checkpointrisk_loadrisklevelid_set', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'checkpointrisk'


class Loadriskrule(models.Model):
    loadriskruleid = models.AutoField(primary_key=True)
    minwindspeed = models.DecimalField(max_digits=12, decimal_places=4)
    maxwindspeed = models.DecimalField(max_digits=12, decimal_places=4, blank=True, null=True)
    windunitid = models.ForeignKey('Unitofmeasurement', models.DO_NOTHING, db_column='windunitid')
    minloadweight = models.DecimalField(max_digits=12, decimal_places=4, blank=True, null=True)
    maxloadweight = models.DecimalField(max_digits=12, decimal_places=4, blank=True, null=True)
    loadunitid = models.ForeignKey('Unitofmeasurement', models.DO_NOTHING, db_column='loadunitid', related_name='loadriskrule_loadunitid_set')
    risklevelid = models.ForeignKey('Risklevel', models.DO_NOTHING, db_column='risklevelid')
    minwindinclusive = models.BooleanField()
    maxwindinclusive = models.BooleanField()
    minloadinclusive = models.BooleanField()
    maxloadinclusive = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'loadriskrule'


class PlayingWithNeon(models.Model):
    name = models.TextField()
    value = models.FloatField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'playing_with_neon'


class Risklevel(models.Model):
    risklevelid = models.AutoField(primary_key=True)
    code = models.CharField(unique=True, max_length=30)
    name = models.CharField(max_length=50)
    severityorder = models.IntegerField(unique=True)
    score = models.IntegerField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'risklevel'


class Route(models.Model):
    routeid = models.BigAutoField(primary_key=True)
    tripid = models.ForeignKey('Trip', models.DO_NOTHING, db_column='tripid')
    routenumber = models.SmallIntegerField()
    distance = models.DecimalField(max_digits=12, decimal_places=2)
    distanceunitid = models.ForeignKey('Unitofmeasurement', models.DO_NOTHING, db_column='distanceunitid')
    apidurationseconds = models.BigIntegerField(blank=True, null=True)
    geometry = models.JSONField()
    providerrouteid = models.CharField(max_length=255, blank=True, null=True)
    createdat = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'route'
        unique_together = (('tripid', 'routenumber'),)


class Routerisksummary(models.Model):
    routerisksummaryid = models.BigAutoField(primary_key=True)
    routeid = models.OneToOneField(Route, models.DO_NOTHING, db_column='routeid')
    notravelpercentage = models.DecimalField(max_digits=5, decimal_places=2)
    severepercentage = models.DecimalField(max_digits=5, decimal_places=2)
    highpercentage = models.DecimalField(max_digits=5, decimal_places=2)
    moderatepercentage = models.DecimalField(max_digits=5, decimal_places=2)
    lowpercentage = models.DecimalField(max_digits=5, decimal_places=2)
    estimatedtraveltimeminutes = models.IntegerField()
    evaluatedat = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'routerisksummary'


class Trip(models.Model):
    tripid = models.BigAutoField(primary_key=True)
    origin = models.CharField(max_length=255)
    destination = models.CharField(max_length=255)
    departuredatetime = models.DateTimeField()
    loadweight = models.DecimalField(max_digits=12, decimal_places=2)
    loadunitid = models.ForeignKey('Unitofmeasurement', models.DO_NOTHING, db_column='loadunitid')
    drivingspeed = models.DecimalField(max_digits=8, decimal_places=2)
    drivingspeedunitid = models.ForeignKey('Unitofmeasurement', models.DO_NOTHING, db_column='drivingspeedunitid', related_name='trip_drivingspeedunitid_set')
    samplinginterval = models.DecimalField(max_digits=8, decimal_places=2)
    samplingunitid = models.ForeignKey('Unitofmeasurement', models.DO_NOTHING, db_column='samplingunitid', related_name='trip_samplingunitid_set')
    breakinterval = models.DecimalField(max_digits=8, decimal_places=2)
    breakduration = models.IntegerField()
    maxdailydrivinghours = models.DecimalField(max_digits=5, decimal_places=2)
    createdat = models.DateTimeField()
    recommendedrouteid = models.ForeignKey(Route, models.DO_NOTHING, db_column='recommendedrouteid', blank=True, null=True)
    routenote = models.CharField(max_length=50, blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'trip'


class Unitofmeasurement(models.Model):
    unitid = models.AutoField(primary_key=True)
    code = models.CharField(unique=True, max_length=30)
    name = models.CharField(max_length=50)
    symbol = models.CharField(max_length=20)

    class Meta:
        managed = False
        db_table = 'unitofmeasurement'


class Weathercondition(models.Model):
    weatherconditionid = models.AutoField(primary_key=True)
    code = models.CharField(unique=True, max_length=30)
    name = models.CharField(max_length=50)
    description = models.TextField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'weathercondition'


class Weatherforecast(models.Model):
    weatherforecastid = models.BigAutoField(primary_key=True)
    checkpointid = models.ForeignKey(Checkpoint, models.DO_NOTHING, db_column='checkpointid')
    forecasttime = models.DateTimeField()
    windspeed = models.DecimalField(max_digits=8, decimal_places=2, blank=True, null=True)
    windunitid = models.ForeignKey(Unitofmeasurement, models.DO_NOTHING, db_column='windunitid', blank=True, null=True)
    rainamount = models.DecimalField(max_digits=8, decimal_places=2, blank=True, null=True)
    rainunitid = models.ForeignKey(Unitofmeasurement, models.DO_NOTHING, db_column='rainunitid', related_name='weatherforecast_rainunitid_set', blank=True, null=True)
    snowamount = models.DecimalField(max_digits=8, decimal_places=2, blank=True, null=True)
    snowunitid = models.ForeignKey(Unitofmeasurement, models.DO_NOTHING, db_column='snowunitid', related_name='weatherforecast_snowunitid_set', blank=True, null=True)
    fetchedat = models.DateTimeField()
    providercode = models.CharField(max_length=50)

    class Meta:
        managed = False
        db_table = 'weatherforecast'
        unique_together = (('checkpointid', 'forecasttime'),)


class Weatherriskrule(models.Model):
    weatherriskruleid = models.AutoField(primary_key=True)
    weatherconditionid = models.ForeignKey(Weathercondition, models.DO_NOTHING, db_column='weatherconditionid')
    risklevelid = models.ForeignKey(Risklevel, models.DO_NOTHING, db_column='risklevelid')
    minvalue = models.DecimalField(max_digits=12, decimal_places=4)
    maxvalue = models.DecimalField(max_digits=12, decimal_places=4, blank=True, null=True)
    mininclusive = models.BooleanField()
    maxinclusive = models.BooleanField()
    unitid = models.ForeignKey(Unitofmeasurement, models.DO_NOTHING, db_column='unitid', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'weatherriskrule'
